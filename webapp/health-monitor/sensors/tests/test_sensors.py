"""Testy usługi sensors: kompensacja BME280, zakresy, buforowanie i generator danych symulowanych."""

import asyncio
from collections import deque
from datetime import timedelta

import pytest

import bme280
import sensor_service
import simulate_history


def calibrated_sensor():
    """Czujnik bez magistrali I²C, z przykładowymi współczynnikami kalibracji z noty katalogowej."""
    s = bme280.BME280.__new__(bme280.BME280)
    s.T1, s.T2, s.T3 = 27504, 26435, -1000
    s.P1, s.P2, s.P3, s.P4, s.P5 = 36477, -10685, 3024, 2855, 140
    s.P6, s.P7, s.P8, s.P9 = -7, 15500, -14600, 6000
    s.H1, s.H2, s.H3, s.H4, s.H5, s.H6 = 75, 362, 0, 324, 50, 30
    return s


# ── Sterownik BME280 ─────────────────────────────────────────────────────────

def test_compensation_matches_datasheet_example():
    s = calibrated_sensor()
    t_fine, t = s._compensate_t(519888)
    assert t == pytest.approx(25.08, abs=0.01)
    assert s._compensate_p(415148, t_fine) == pytest.approx(1006.53, abs=0.01)


def test_humidity_is_clamped_to_0_100():
    s = calibrated_sensor()
    t_fine, _ = s._compensate_t(519888)
    assert s._compensate_h(0, t_fine) == 0.0
    assert s._compensate_h(65535, t_fine) == 100.0


def test_values_outside_sensor_range_become_none():
    out = bme280.within_range({"temperature": 95.0, "humidity": 40.0, "pressure": 250.0})
    assert out == {"temperature": None, "humidity": 40.0, "pressure": None}


def test_measurement_time_follows_oversampling():
    s = calibrated_sensor()
    s.os_t, s.os_p, s.os_h = 2, 16, 1
    # 1,25 + 2,3·2 + (2,3·16 + 0,575) + (2,3·1 + 0,575) = 46,1 ms
    assert s._measurement_time_s() == pytest.approx(0.0461, abs=0.0001)


# ── Bufor przy niedostępnej bazie ────────────────────────────────────────────

def test_flush_keeps_buffer_when_database_is_down(monkeypatch):
    async def fail(*a, **k):
        raise OSError("connection refused")
    monkeypatch.setattr(sensor_service.asyncpg, "connect", fail)
    buf = deque([("bme280", "t1", 20.0, 40.0, 1000.0)])
    with pytest.raises(OSError):
        asyncio.run(sensor_service.flush(buf))
    assert len(buf) == 1


def test_flush_writes_all_buffered_rows_and_clears_buffer(monkeypatch):
    written = []

    class FakeTransaction:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

    class FakeConn:
        def transaction(self): return FakeTransaction()
        async def executemany(self, sql, rows): written.extend(rows)
        async def close(self): pass

    async def connect(*a, **k):
        return FakeConn()
    monkeypatch.setattr(sensor_service.asyncpg, "connect", connect)
    buf = deque([("bme280", f"t{i}", 20.0, 40.0, 1000.0) for i in range(3)])
    asyncio.run(sensor_service.flush(buf))
    assert len(written) == 3 and len(buf) == 0


# ── Generator danych symulowanych ────────────────────────────────────────────

@pytest.fixture(scope="module")
def simulated():
    return simulate_history.generate(seed=20260110, sensor="bme280-sim")


def test_simulation_is_marked_and_minute_spaced(simulated):
    assert {r[0] for r in simulated} == {"bme280-sim"}
    steps = {b[1] - a[1] for a, b in zip(simulated[:500], simulated[1:500])}
    assert steps == {timedelta(minutes=1)}


def test_simulation_has_gaps_in_two_nights(simulated):
    local = [r[1].astimezone(simulate_history.TZ) for r in simulated]
    for gap_start, gap_end in simulate_history.GAPS:
        assert not any(gap_start <= t < gap_end for t in local)


def test_simulation_stays_in_plausible_ranges(simulated):
    temps = [r[2] for r in simulated]
    rh = [r[3] for r in simulated]
    p = [r[4] for r in simulated]
    assert 15 < min(temps) and max(temps) < 25
    assert 25 <= min(rh) and max(rh) <= 70
    assert 988 <= min(p) and max(p) <= 1015.5
