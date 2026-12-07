"""Testy parserów importu danych (Mi Fitness, Garmin, ankiety, ciśnienie)."""

import csv
import json
from datetime import date, datetime, timedelta

import garmin_sync
import import_pressure_csv
import import_survey_csv
import miband_sync

# 2026-02-25 12:00 UTC
TS = 1772020800


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


# ── Mi Fitness: dzienne agregaty ─────────────────────────────────────────────

AGG_HEADER = ["Uid", "Sid", "Tag", "Key", "Time", "Value", "UpdateTime"]


def test_mifitness_uses_daily_report_and_ignores_daily_mark(tmp_path):
    csv_path = write_csv(tmp_path / "agg.csv", AGG_HEADER, [
        ["1", "s", "daily_report", "heart_rate", TS, json.dumps({"avg_hr": 68, "max_hr": 150, "avg_rhr": 52}), ""],
        # znacznik z tym samym kluczem i czasem nie może nadpisać pomiaru
        ["1", "s", "daily_mark", "heart_rate", TS, json.dumps({"has_data": True}), ""],
        ["1", "s", "daily_report", "stress", TS, json.dumps({"avg_stress": 31, "max_stress": 80}), ""],
        ["1", "s", "daily_report", "sleep", TS, json.dumps({"total_duration": 455, "sleep_deep_duration": 90,
                                                             "sleep_light_duration": 280,
                                                             "sleep_rem_duration": 85, "sleep_score": 78}), ""],
    ])
    rows = miband_sync._parse_mifitness_aggregated_csv(csv_path)
    assert len(rows) == 1
    day = rows[0]
    assert day["date"] == date(2026, 2, 25) and day["source"] == "miband"
    assert (day["avg_hr"], day["max_hr"], day["resting_hr"]) == (68, 150, 52)
    assert (day["avg_stress"], day["max_stress"]) == (31, 80)
    assert (day["sleep_total_min"], day["sleep_score"]) == (455, 78)


def test_mifitness_zero_resting_hr_and_spo2_are_missing(tmp_path):
    csv_path = write_csv(tmp_path / "agg.csv", AGG_HEADER, [
        ["1", "s", "daily_report", "heart_rate", TS, json.dumps({"avg_hr": 70, "avg_rhr": 0}), ""],
        ["1", "s", "daily_report", "spo2", TS, json.dumps({"avg_spo2": 0}), ""],
    ])
    day = miband_sync._parse_mifitness_aggregated_csv(csv_path)[0]
    assert day["resting_hr"] is None and day["spo2"] is None


def test_mifitness_day_with_only_marks_is_dropped(tmp_path):
    csv_path = write_csv(tmp_path / "agg.csv", AGG_HEADER, [
        ["1", "s", "daily_mark", "heart_rate", TS, json.dumps({"has_data": True}), ""],
        ["1", "s", "daily_report", "steps", TS, "not json", ""],
    ])
    assert miband_sync._parse_mifitness_aggregated_csv(csv_path) == []


# ── Mi Fitness: treningi ─────────────────────────────────────────────────────

def test_mifitness_sport_record_converts_speed_and_uses_negative_id(tmp_path):
    value = {"start_time": TS, "duration": 1800, "distance": 5000, "calories": 350,
             "avg_hrm": 145, "max_hrm": 170, "avg_speed": 36.0, "max_speed": 18.0, "train_load": 90}
    csv_path = write_csv(tmp_path / "sport.csv", ["Uid", "Sid", "Key", "Time", "Value"],
                         [["1", "s", "outdoor_running", TS, json.dumps(value)]])
    row = miband_sync._parse_mifitness_sport_record_csv(csv_path)[0]
    assert row["garmin_activity_id"] == -TS and row["source"] == "miband"
    assert row["sport_type"] == "outdoor_running"
    assert row["avg_speed_mps"] == 10.0 and row["max_speed_mps"] == 5.0   # km/h → m/s
    assert row["start_time"].isoformat() == "2026-02-25T12:00:00+00:00"


def test_file_hash_is_md5_of_content(tmp_path):
    a = tmp_path / "a.csv"
    a.write_bytes(b"abc")
    assert miband_sync._file_hash(a) == "900150983cd24fb0d6963f7d28e17f72"


# ── Garmin ───────────────────────────────────────────────────────────────────

def test_garmin_sleep_seconds_to_minutes():
    parsed = garmin_sync._parse_sleep({"dailySleepDTO": {
        "sleepTimeSeconds": 27000, "deepSleepSeconds": 5400, "lightSleepSeconds": 16200,
        "remSleepSeconds": 5400, "sleepScores": {"overall": {"value": 82}}}})
    assert parsed == {"sleep_total_min": 450, "sleep_deep_min": 90, "sleep_light_min": 270,
                      "sleep_rem_min": 90, "sleep_score": 82}
    assert garmin_sync._parse_sleep(None) == {}


def test_garmin_hrv_last_night_with_weekly_fallback():
    assert garmin_sync._parse_hrv({"hrvSummary": {"lastNight": 64, "weeklyAvg": 60}}) == {"hrv": 64}
    assert garmin_sync._parse_hrv([{"hrvSummary": {"lastNight": None, "weeklyAvg": 60}}]) == {"hrv": 60}
    assert garmin_sync._parse_hrv(None) == {}


def test_has_useful_data():
    assert not garmin_sync.has_useful_data({"date": date(2026, 1, 1), "source": "garmin"})
    assert garmin_sync.has_useful_data({"date": date(2026, 1, 1), "steps": 0})


# ── Import ankiet ────────────────────────────────────────────────────────────

def test_survey_csv_rescales_stress_and_skips_bad_rows(tmp_path):
    csv_path = write_csv(tmp_path / "s.csv", ["Data", "Radość", "Podekscytowanie", "Pewność siebie", "Stres"], [
        ["11.01.2026", 8, 9, 9, 0],
        ["12.01.2026", 5, 5, 5, 9],
        ["13.01.2026", 4, 3, 6, 3],
        ["zła data", 1, 1, 1, 1],
    ])
    rows = import_survey_csv._parse_csv(csv_path)
    assert [r["vas_stress"] for r in rows] == [0, 100, 33]
    assert rows[0]["date"] == date(2026, 1, 11) and rows[0]["sam_valence"] == 8


# ── Import ciśnienia ─────────────────────────────────────────────────────────

def test_pressure_csv_parses_both_hour_formats_in_warsaw_time(tmp_path):
    csv_path = write_csv(tmp_path / "p.csv", ["Date", "Hour", "SYS", "DIA", "PUL", "Notes"], [
        ["2026-02-24", "09:24:00", 131, 74, 102, "pompki, herbata, śniadanie"],
        ["2026-03-30", "13:37", 124, 62, 71, ""],
        ["2026-03-31", "brak", 1, 1, 1, ""],
    ])
    rows = import_pressure_csv._parse_csv(csv_path)
    assert len(rows) == 2
    winter, summer = rows
    assert (winter["sys"], winter["dia"], winter["pulse"]) == (131, 74, 102)
    assert winter["notes"] == "pompki, herbata, śniadanie" and summer["notes"] is None
    assert winter["measured_at"].utcoffset() == timedelta(hours=1)   # czas zimowy
    assert summer["measured_at"].utcoffset() == timedelta(hours=2)   # czas letni
    assert summer["measured_at"].replace(tzinfo=None) == datetime(2026, 3, 30, 13, 37)
