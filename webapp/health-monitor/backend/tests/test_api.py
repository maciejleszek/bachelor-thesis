"""Testy punktów końcowych REST API (FastAPI TestClient + baza health_test)."""

import statistics
from datetime import date, timedelta

METRICS_UPSERT = """
    INSERT INTO daily_metrics (date, source, avg_hr, resting_hr, hrv, spo2, steps,
                               avg_stress, max_stress, sleep_total_min, sleep_deep_min, sleep_score)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
"""


def metric(d, source="garmin", avg_hr=None, resting_hr=None, hrv=None, spo2=None, steps=None,
           avg_stress=None, max_stress=None, sleep_total_min=None, sleep_deep_min=None, sleep_score=None):
    return (d, source, avg_hr, resting_hr, hrv, spo2, steps, avg_stress, max_stress,
            sleep_total_min, sleep_deep_min, sleep_score)


# ── Podstawowe ───────────────────────────────────────────────────────────────

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_openapi_docs_available(client):
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert "/analysis/correlation" in paths and "/environment/nightly" in paths


# ── Ankiety ──────────────────────────────────────────────────────────────────

def test_survey_create_list_delete(client, db):
    body = {"date": "2026-02-10", "sam_valence": 6, "sam_arousal": 4,
            "sam_dominance": 6, "vas_stress": 35, "notes": "test"}
    created = client.post("/surveys", json=body)
    assert created.status_code == 201, created.text

    listed = client.get("/surveys").json()
    assert len(listed) == 1 and listed[0]["vas_stress"] == 35 and listed[0]["date"] == "2026-02-10"

    assert client.delete(f"/surveys/{created.json()['id']}").status_code == 204
    assert client.get("/surveys").json() == []


def test_survey_out_of_range_rejected_with_422(client, db):
    assert client.post("/surveys", json={"vas_stress": 150}).status_code == 422
    assert client.post("/surveys", json={"sam_valence": 10}).status_code == 422
    assert client.post("/surveys", json={"sam_arousal": -1}).status_code == 422
    assert db.fetch("SELECT * FROM surveys") == []


def test_database_check_constraint_also_guards_ranges(db):
    import asyncpg
    import pytest
    with pytest.raises(asyncpg.CheckViolationError):
        db.execute("INSERT INTO surveys (vas_stress) VALUES (101)")


# ── Dzienne metryki i dashboard ──────────────────────────────────────────────

def test_metrics_without_source_returns_one_row_per_day_garmin_first(client, db):
    d = date.today() - timedelta(days=1)
    db.executemany(METRICS_UPSERT, [metric(d, "garmin", avg_hr=60), metric(d, "miband", avg_hr=70)])

    rows = client.get("/metrics", params={"days": 10}).json()
    assert len(rows) == 1 and rows[0]["source"] == "garmin" and rows[0]["avg_hr"] == 60

    miband = client.get("/metrics", params={"days": 10, "source": "miband"}).json()
    assert [r["avg_hr"] for r in miband] == [70]


def test_metrics_unique_per_date_and_source(db):
    import asyncpg
    import pytest
    db.executemany(METRICS_UPSERT, [metric(date(2026, 1, 1))])
    with pytest.raises(asyncpg.UniqueViolationError):
        db.executemany(METRICS_UPSERT, [metric(date(2026, 1, 1))])


def test_summary_merges_sources_per_field_and_ignores_stress_sentinel(client, db):
    end = date(2026, 2, 26)
    db.executemany(METRICS_UPSERT, [
        # Garmin ma tylko HRV, a stres -1 to jego znacznik braku pomiaru
        metric(end, "garmin", hrv=71, avg_stress=-1),
        metric(end, "miband", avg_hr=67, steps=5000, avg_stress=30),
        # dzień spoza 7-dniowego okna
        metric(end - timedelta(days=7), "garmin", avg_hr=99),
    ])
    data = client.get("/summary", params={"end": end.isoformat()}).json()
    assert len(data["metrics"]) == 1
    day = data["metrics"][0]
    assert day["source"] == "garmin"
    assert (day["hrv"], day["avg_hr"], day["steps"], day["avg_stress"]) == (71, 67, 5000, 30)


def test_summary_includes_blood_pressure_from_selected_week(client, db):
    db.execute("""INSERT INTO blood_pressure (measured_at, sys, dia, pulse)
                  VALUES ('2026-02-26 08:01 Europe/Warsaw', 128, 69, 84),
                         ('2026-03-10 08:00 Europe/Warsaw', 140, 90, 80)""")
    bp = client.get("/summary", params={"end": "2026-02-26"}).json()["blood_pressure"]
    assert [(r["sys"], r["dia"]) for r in bp] == [(128, 69)]


def test_blood_pressure_post_and_get(client, db):
    assert client.post("/blood-pressure", json={"sys": 120, "dia": 80, "pulse": 70}).status_code == 201
    rows = client.get("/blood-pressure").json()
    assert (rows[0]["sys"], rows[0]["dia"], rows[0]["pulse"]) == (120, 80, 70)
    assert client.post("/blood-pressure", json={"sys": 120}).status_code == 422


# ── Analiza korelacji ────────────────────────────────────────────────────────

def _seed_correlation(db):
    """8 dni z ankietą; w 2 dniach znaczniki braków (stres -1, tętno 0), w 1 krótki sen."""
    start = date(2026, 3, 1)
    vas = [10, 20, 30, 40, 50, 60, 70, 80]
    stress = [50, 45, 40, 38, 30, 25, -1, 15]          # dzień 6: -1 = brak pomiaru
    rhr = [60, 58, 59, 57, 0, 55, 54, 53]               # dzień 4: 0 = brak pomiaru
    sleep = [480, 470, 120, 460, 450, 440, 430, 420]    # dzień 2: 2 h — zdjęty zegarek
    rows, surveys = [], []
    for i in range(8):
        d = start + timedelta(days=i)
        rows.append(metric(d, "garmin", resting_hr=rhr[i], avg_stress=stress[i],
                           sleep_total_min=sleep[i], sleep_score=70 + i, spo2=95, hrv=60 + i))
        surveys.append((d, vas[i]))
    db.executemany(METRICS_UPSERT, rows)
    db.executemany("INSERT INTO surveys (date, vas_stress) VALUES ($1, $2)", surveys)
    return vas, stress, rhr, sleep


def test_correlation_matches_pearson_on_cleaned_data(client, db):
    vas, stress, rhr, sleep = _seed_correlation(db)
    res = client.get("/analysis/correlation").json()
    corr = res["correlations"]
    assert len(res["pairs"]) == 8

    clean_stress = [(v, s) for v, s in zip(vas, stress) if s >= 0]
    assert corr["avg_stress"]["n"] == 7
    assert corr["avg_stress"]["r"] == round(statistics.correlation(*zip(*clean_stress)), 3)

    clean_rhr = [(v, h) for v, h in zip(vas, rhr) if 30 <= h <= 120]
    assert corr["resting_hr"]["n"] == 7
    assert corr["resting_hr"]["r"] == round(statistics.correlation(*zip(*clean_rhr)), 3)

    # noc krótsza niż 3 h nie liczy się ani do czasu snu, ani do sleep score
    assert corr["sleep_total_min"]["n"] == 7 and corr["sleep_score"]["n"] == 7


def test_correlation_constant_series_gives_no_r(client, db):
    _seed_correlation(db)
    # SpO2 = 95 każdego dnia — korelacja nieokreślona
    assert client.get("/analysis/correlation").json()["correlations"]["spo2"]["r"] is None


def test_correlation_prefers_garmin_row_over_miband(client, db):
    d = date(2026, 3, 1)
    db.executemany(METRICS_UPSERT, [metric(d, "garmin", hrv=60), metric(d, "miband", hrv=99)])
    db.execute("INSERT INTO surveys (date, vas_stress) VALUES ($1, 50)", d)
    pairs = client.get("/analysis/correlation").json()["pairs"]
    assert pairs[0]["hrv"] == 60


def test_training_recovery_pairs_training_with_next_day(client, db):
    db.execute("""INSERT INTO activities (garmin_activity_id, sport_type, start_time, training_load)
                  VALUES (1, 'running', '2026-03-01 18:00+01', 120)""")
    db.executemany(METRICS_UPSERT, [metric(date(2026, 3, 2), "garmin", sleep_total_min=450, sleep_score=81)])
    db.execute("INSERT INTO surveys (date, vas_stress) VALUES ('2026-03-02', 20)")
    pair = client.get("/analysis/training-recovery").json()["pairs"][0]
    assert pair["training_date"] == "2026-03-01"
    assert (pair["next_sleep_score"], pair["next_vas_stress"]) == (81, 20)


# ── Środowisko (BME280) ──────────────────────────────────────────────────────

INSERT_NIGHT = """
    INSERT INTO environment (sensor, ts, temperature, humidity, pressure)
    SELECT 'bme280', ts, 20.0, 40.0, 1000.0
    FROM generate_series($1::text::timestamptz, $2::text::timestamptz - INTERVAL '1 minute',
                         INTERVAL '1 minute') ts
"""


def test_environment_latest_empty_then_latest_reading(client, db):
    assert client.get("/environment/latest").json() is None
    db.execute(INSERT_NIGHT, "2026-02-24 23:00 Europe/Warsaw", "2026-02-24 23:05 Europe/Warsaw")
    latest = client.get("/environment/latest").json()
    assert latest["sensor"] == "bme280" and latest["ts"].startswith("2026-02-24T22:04")


def test_nightly_view_assigns_night_to_morning_date(client, db):
    db.execute(INSERT_NIGHT, "2026-02-24 23:00 Europe/Warsaw", "2026-02-25 07:00 Europe/Warsaw")
    rows = client.get("/environment/nightly", params={"days": 5}).json()
    assert len(rows) == 1
    night = rows[0]
    assert night["date"] == "2026-02-25"
    assert (night["n_readings"], night["n_expected"], night["complete"]) == (480, 480, True)
    assert float(night["temp_mean"]) == 20.0


def test_nightly_view_handles_dst_change(client, db):
    # noc 28/29.03.2026: zmiana czasu na letni, noc trwa 7 h → 420 odczytów to komplet
    db.execute(INSERT_NIGHT, "2026-03-28 23:00 Europe/Warsaw", "2026-03-29 07:00 Europe/Warsaw")
    night = client.get("/environment/nightly").json()[0]
    assert (night["date"], night["n_readings"], night["n_expected"], night["complete"]) == \
           ("2026-03-29", 420, 420, True)


def test_nightly_view_marks_incomplete_night(client, db):
    db.execute(INSERT_NIGHT, "2026-02-24 23:00 Europe/Warsaw", "2026-02-25 02:00 Europe/Warsaw")
    night = client.get("/environment/nightly").json()[0]
    assert night["n_readings"] == 180 and night["complete"] is False


def test_environment_returns_day_window_around_night(client, db):
    # odczyty od 24.02 10:00 do 25.02 14:00 — okno nocy 25.02 to 24.02 12:00–25.02 12:00
    db.execute(INSERT_NIGHT, "2026-02-24 10:00 Europe/Warsaw", "2026-02-25 14:00 Europe/Warsaw")
    data = client.get("/environment", params={"night": "2026-02-25"}).json()
    assert len(data["readings"]) == 24 * 60
    assert data["night_start"].startswith("2026-02-24T22:00")   # 23:00 czasu zimowego
    assert data["night_end"].startswith("2026-02-25T06:00")     # 7:00 czasu zimowego
    assert client.get("/environment", params={"night": "abc"}).status_code == 422
