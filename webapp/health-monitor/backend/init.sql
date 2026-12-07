-- Ankiety SAM + VAS
CREATE TABLE IF NOT EXISTS surveys (
    id          SERIAL PRIMARY KEY,
    date        DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- SAM (0–9)
    sam_valence    SMALLINT CHECK (sam_valence BETWEEN 0 AND 9),
    sam_arousal    SMALLINT CHECK (sam_arousal BETWEEN 0 AND 9),
    sam_dominance  SMALLINT CHECK (sam_dominance BETWEEN 0 AND 9),
    -- VAS (0–100)
    vas_stress     SMALLINT CHECK (vas_stress BETWEEN 0 AND 100),
    notes       TEXT
);

-- Dane z opasek (dzienne agregaty)
CREATE TABLE IF NOT EXISTS daily_metrics (
    id               SERIAL PRIMARY KEY,
    date             DATE NOT NULL,
    source           VARCHAR(32) NOT NULL,   -- 'miband' | 'garmin'
    avg_hr           NUMERIC(5,1),
    max_hr           NUMERIC(5,1),
    resting_hr       NUMERIC(5,1),
    hrv              NUMERIC(6,2),
    spo2             NUMERIC(4,1),
    steps            INTEGER,
    avg_stress       NUMERIC(5,1),
    max_stress       NUMERIC(5,1),
    sleep_total_min  INTEGER,
    sleep_deep_min   INTEGER,
    sleep_light_min  INTEGER,
    sleep_rem_min    INTEGER,
    sleep_score      NUMERIC(4,1),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (date, source)
);

-- Ciśnienie
CREATE TABLE IF NOT EXISTS blood_pressure (
    id         SERIAL PRIMARY KEY,
    measured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sys        SMALLINT,
    dia        SMALLINT,
    pulse      SMALLINT,
    notes      TEXT
);

-- Aktywności / treningi (Garmin + Mi Band)
CREATE TABLE IF NOT EXISTS activities (
    id                 SERIAL PRIMARY KEY,
    garmin_activity_id BIGINT UNIQUE NOT NULL,  -- dla Mi Band: syntetyczne ujemne ID
    source             VARCHAR(32) NOT NULL DEFAULT 'garmin',  -- 'garmin' | 'miband'
    name               TEXT,
    sport_type         VARCHAR(64) NOT NULL,   -- typeKey: running, cycling, swimming, ...
    start_time         TIMESTAMPTZ NOT NULL,
    duration_sec       NUMERIC(10,1),
    distance_m         NUMERIC(10,1),
    calories           NUMERIC(7,1),
    avg_hr             NUMERIC(5,1),
    max_hr             NUMERIC(5,1),
    avg_speed_mps      NUMERIC(6,3),
    max_speed_mps      NUMERIC(6,3),
    elevation_gain_m   NUMERIC(7,1),
    aerobic_te         NUMERIC(4,1),
    anaerobic_te       NUMERIC(4,1),
    training_load      NUMERIC(7,1),
    raw                JSONB,
    splits_raw         JSONB,   -- surowa odpowiedź get_activity_splits
    hr_zones_raw       JSONB,   -- surowa odpowiedź get_activity_hr_in_timezones
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_activities_sport_type ON activities (sport_type);
CREATE INDEX IF NOT EXISTS idx_activities_start_time ON activities (start_time);

-- Dane środowiskowe z sypialni (RPi + BME280, usługa sensors), odczyt co 60 s.
-- sensor: 'bme280' dla czujnika, 'bme280-sim' dla danych symulowanych
-- (simulate_history.py). Wartość spoza zakresu pracy czujnika = NULL.
CREATE TABLE IF NOT EXISTS environment (
    sensor      VARCHAR(32) NOT NULL,
    ts          TIMESTAMPTZ NOT NULL,
    temperature NUMERIC(4,1),   -- °C
    humidity    NUMERIC(4,1),   -- % RH
    pressure    NUMERIC(6,1),   -- hPa
    PRIMARY KEY (sensor, ts)
);

-- Agregaty nocne (23:00–7:00 czasu Europe/Warsaw), noc przypisana do daty
-- poranka — tak samo jak sen w daily_metrics. Przesunięcie o 1 h sprawia,
-- że 23:00–23:59 trafia już na datę następnego dnia.
CREATE OR REPLACE VIEW environment_nightly AS
SELECT n.*,
       -- Oczekiwana liczba odczytów minutowych wynika z rzeczywistej długości nocy
       -- (przy zmianie czasu 420 albo 540 zamiast 480 minut)
       e.n_expected,
       n.n_readings >= 0.9 * e.n_expected AS complete
FROM (
    SELECT
        sensor,
        ((ts AT TIME ZONE 'Europe/Warsaw') + INTERVAL '1 hour')::date AS date,
        ROUND(AVG(temperature), 1) AS temp_mean,
        MIN(temperature)           AS temp_min,
        MAX(temperature)           AS temp_max,
        ROUND(AVG(humidity), 1)    AS rh_mean,
        ROUND(AVG(pressure), 1)    AS p_mean,
        COUNT(*)                   AS n_readings
    FROM environment
    WHERE (ts AT TIME ZONE 'Europe/Warsaw')::time >= TIME '23:00'
       OR (ts AT TIME ZONE 'Europe/Warsaw')::time <  TIME '07:00'
    GROUP BY sensor, date
) n
CROSS JOIN LATERAL (
    SELECT (EXTRACT(EPOCH FROM ((n.date + TIME '07:00') AT TIME ZONE 'Europe/Warsaw')
                             - (((n.date - 1) + TIME '23:00') AT TIME ZONE 'Europe/Warsaw')) / 60)::int
           AS n_expected
) e;

-- Status ostatniego syncu per źródło (garmin_metrics, garmin_activities, miband) —
-- do pokazania w UI "ostatni refresh"
CREATE TABLE IF NOT EXISTS sync_log (
    source           VARCHAR(32) PRIMARY KEY,
    last_attempt_at  TIMESTAMPTZ,
    last_success_at  TIMESTAMPTZ,
    last_error       TEXT
);
