-- Migracja istniejącej bazy do nowego schematu tabeli environment (BME280).
-- init.sql wykonuje się tylko przy pierwszym starcie wolumenu postgres_data,
-- więc na działającej instalacji trzeba to uruchomić ręcznie:
--
--   docker compose exec -T db psql -U health -d health < backend/migrations/001_environment_bme280.sql
--
-- Stara tabela (recorded_at, co2_ppm) z prototypu nigdy nie była zapisywana;
-- usuwamy ją tylko wtedy, gdy jest pusta, żeby nie stracić danych.

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'environment' AND column_name = 'recorded_at') THEN
        IF EXISTS (SELECT 1 FROM environment) THEN
            RAISE EXCEPTION 'Stara tabela environment zawiera dane — przenieś je ręcznie';
        END IF;
        DROP TABLE environment;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS environment (
    sensor      VARCHAR(32) NOT NULL,
    ts          TIMESTAMPTZ NOT NULL,
    temperature NUMERIC(4,1),
    humidity    NUMERIC(4,1),
    pressure    NUMERIC(6,1),
    PRIMARY KEY (sensor, ts)
);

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
