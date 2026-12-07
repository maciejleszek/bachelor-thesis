"""
Generator SYMULOWANYCH danych BME280 do testów i zrzutów ekranu.

Czujnik nie był podłączony w okresie zbierania pozostałych danych, więc
historii nie da się odtworzyć. Skrypt wypełnia tabelę environment odczytami
co 1 min pod osobną nazwą czujnika (domyślnie 'bme280-sim'), dzięki czemu
dane symulowane nigdy nie mieszają się z odczytami z prawdziwego czujnika,
a interfejs oznacza je jako symulowane.

Model (parametry dobrane do opisu sypialni w pracy):
  - temperatura: profil dobowy — w nocy średnio ~20,6 °C (19,2–21,8),
    wieczorem ~22 °C, krótki spadek przy porannym wietrzeniu;
  - wilgotność: 38–40% w nocy w styczniu i lutym, ~48% w kwietniu,
    spada przy wietrzeniu i rośnie z temperaturą odwrotnie;
  - ciśnienie: przebieg synoptyczny 988–1015 hPa + słaby pływ dobowy;
  - brak danych w nocach 17/18.02 i 2/3.04 (symulowana przerwa w zasilaniu).

Uruchomienie (z katalogu webapp/health-monitor):
  docker compose run --rm --no-deps sensors-sim
  docker compose run --rm --no-deps sensors-sim --dry-run   # same statystyki
"""

import argparse
import asyncio
import math
import os
import random
from datetime import date, datetime, timedelta, timezone
from statistics import mean
from zoneinfo import ZoneInfo

import asyncpg

TZ = ZoneInfo("Europe/Warsaw")
DB_URL = os.getenv("DATABASE_URL", "postgresql://health:changeme@localhost:5432/health")

START = datetime(2026, 1, 10, 12, 0, tzinfo=TZ)
END = datetime(2026, 5, 3, 12, 0, tzinfo=TZ)

# (początek, koniec) przerw — czas lokalny
GAPS = [
    (datetime(2026, 2, 17, 21, 40, tzinfo=TZ), datetime(2026, 2, 18, 8, 25, tzinfo=TZ)),
    (datetime(2026, 4, 2, 22, 10, tzinfo=TZ), datetime(2026, 4, 3, 7, 50, tzinfo=TZ)),
]

# Bazowa wilgotność dzienna (bez efektu nocy i temperatury) — kotwice po dacie
RH_BASE = [
    (date(2026, 1, 10), 38.0), (date(2026, 2, 15), 37.3), (date(2026, 3, 1), 38.0),
    (date(2026, 3, 25), 42.5), (date(2026, 4, 10), 47.3), (date(2026, 4, 30), 47.7),
    (date(2026, 5, 3), 47.9),
]


def interp(points, x):
    """Interpolacja liniowa po posortowanej liście (x, y)."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


class Cursor:
    """Interpolacja dla rosnących x — kursor tylko się przesuwa, więc O(1) na punkt."""

    def __init__(self, points):
        self.points, self.i = points, 0

    def __call__(self, x):
        pts = self.points
        while self.i < len(pts) - 2 and x > pts[self.i + 1][0]:
            self.i += 1
        (x0, y0), (x1, y1) = pts[self.i], pts[self.i + 1]
        x = min(max(x, x0), x1)
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def build_model(rng: random.Random):
    first = START.date() - timedelta(days=1)
    days = [first + timedelta(days=i) for i in range((END.date() - first).days + 2)]

    # Średnia nocna temperatury dla nocy kończącej się rano danego dnia (AR(1) między nocami)
    night_t, prev = {}, 0.0
    for d in days + [days[-1] + timedelta(days=1)]:
        prev = 0.6 * prev + rng.gauss(0, 0.5)
        night_t[d] = min(21.8, max(19.2, 20.5 + prev))

    # Kotwice profilu dobowego temperatury: (godzina lokalna, wartość)
    t_anchors = []
    for d in days:
        tn, tn_next = night_t[d], night_t[d + timedelta(days=1)]
        evening = 22.0 + rng.gauss(0, 0.25)
        for h, v in [(0, tn + 0.35), (3, tn - 0.1), (6, tn - 0.35), (7, tn - 0.3),
                     (9, 21.0 + rng.gauss(0, 0.2)), (12, 21.4 + rng.gauss(0, 0.2)),
                     (16, 21.6 + rng.gauss(0, 0.2)), (19, evening), (21.5, evening + 0.1),
                     (23, tn_next + 0.6)]:
            t_anchors.append((datetime(d.year, d.month, d.day, tzinfo=TZ) + timedelta(hours=h), v))
    t_anchors = [(t.timestamp(), v) for t, v in sorted(t_anchors)]

    # Poranne wietrzenie: start, głębokość spadku T i RH (nie każdego dnia)
    airing = {}
    for d in days:
        if rng.random() < 0.85:
            start = datetime(d.year, d.month, d.day, 7, 10, tzinfo=TZ) + timedelta(minutes=rng.uniform(0, 45))
            airing[d] = (start.timestamp(), rng.uniform(1.5, 3.0), rng.uniform(3.0, 6.0))

    # Dzienne przesunięcie wilgotności (pogoda), AR(1)
    rh_offset, prev = {}, 0.0
    for d in days:
        prev = 0.7 * prev + rng.gauss(0, 0.7)
        rh_offset[d] = prev

    # Ciśnienie: suma fal synoptycznych o losowych fazach, przeskalowana do zakresu
    t0, t1 = START.timestamp(), END.timestamp()
    waves = [(p * 86400, a, rng.uniform(0, 2 * math.pi))
             for p, a in [(2.7, 2.0), (4.1, 3.0), (6.3, 4.0), (9.5, 3.0), (16.0, 2.5)]]
    hourly = [t0 + i * 3600 for i in range(int((t1 - t0) // 3600) + 2)]
    raw = [sum(a * math.sin(2 * math.pi * t / p + ph) for p, a, ph in waves) for t in hourly]
    lo, hi = min(raw), max(raw)
    p_hourly = [(t, 989.0 + (r - lo) / (hi - lo) * 25.0) for t, r in zip(hourly, raw)]

    return t_anchors, airing, rh_offset, p_hourly


def airing_effect(ts: float, airing_day):
    """Spadek (≥0) w chwili ts: liniowo przez 8 min, potem wykładniczy powrót (τ = 25 min)."""
    if not airing_day:
        return 0.0, 0.0
    start, d_t, d_rh = airing_day
    dt = (ts - start) / 60.0
    if dt < 0 or dt > 180:
        return 0.0, 0.0
    k = dt / 8.0 if dt < 8 else math.exp(-(dt - 8) / 25.0)
    return d_t * k, d_rh * k


def night_ramp(local: datetime) -> float:
    """0 w dzień, rośnie od 23:00 do 1 o 7:00 (oddech śpiącej osoby przy zamkniętych drzwiach)."""
    h = local.hour + local.minute / 60.0
    if h >= 23:
        return (h - 23) / 8.0
    if h < 7:
        return (h + 1) / 8.0
    if h < 8:
        return 1.0 - (h - 7)
    return 0.0


def generate(seed: int, sensor: str):
    rng = random.Random(seed)
    t_anchors, airing, rh_offset, p_hourly = build_model(rng)
    temp_at, pressure_at = Cursor(t_anchors), Cursor(p_hourly)
    rh_points = [(d.toordinal(), v) for d, v in RH_BASE]
    rh_base = {d: interp(rh_points, d.toordinal()) for d in rh_offset}
    rows = []
    noise_t = noise_rh = noise_p = 0.0
    ts = START.astimezone(timezone.utc)
    end = END.astimezone(timezone.utc)
    while ts <= end:
        local = ts.astimezone(TZ)
        if not any(a <= local < b for a, b in GAPS):
            x = ts.timestamp()
            noise_t = 0.98 * noise_t + rng.gauss(0, 0.02)
            noise_rh = 0.97 * noise_rh + rng.gauss(0, 0.06)
            noise_p = 0.9 * noise_p + rng.gauss(0, 0.03)

            drop_t, drop_rh = airing_effect(x, airing.get(local.date()))
            t = temp_at(x) - drop_t + noise_t
            rh = (rh_base[local.date()] + rh_offset[local.date()] + 1.8 * night_ramp(local)
                  - 1.2 * (t - 21.0) - drop_rh + noise_rh)
            p = pressure_at(x) + 0.5 * math.sin(2 * math.pi * x / 43200) + noise_p
            rows.append((sensor, ts, round(t, 1), round(min(70.0, max(25.0, rh)), 1), round(p, 1)))
        ts += timedelta(minutes=1)
    return rows


def summarize(rows):
    nights = {}
    for _, ts, t, rh, p in rows:
        local = ts.astimezone(TZ)
        if local.hour >= 23 or local.hour < 7:
            nights.setdefault((local + timedelta(hours=1)).date(), []).append((t, rh, p))
    means = {d: (mean(v[0] for v in vals), mean(v[1] for v in vals)) for d, vals in nights.items()}
    t_means = [m[0] for m in means.values()]
    print(f"Odczytów: {len(rows)}, nocy: {len(means)}")
    print(f"Temperatura nocna: średnio {mean(t_means):.1f} °C, zakres średnich {min(t_means):.1f}–{max(t_means):.1f} °C")
    for month in range(1, 6):
        rh = [m[1] for d, m in means.items() if d.month == month]
        if rh:
            print(f"  RH nocna, miesiąc {month:02d}: {mean(rh):.1f}%")
    ps = [r[4] for r in rows]
    print(f"Ciśnienie: {min(ps):.1f}–{max(ps):.1f} hPa")
    missing = [d for d in (date(2026, 2, 18), date(2026, 4, 3)) if d not in means]
    print("Brak nocy:", ", ".join(d.isoformat() for d in missing))


async def save(rows, sensor: str):
    conn = await asyncpg.connect(DB_URL)
    try:
        async with conn.transaction():
            await conn.execute("DELETE FROM environment WHERE sensor = $1 AND ts BETWEEN $2 AND $3",
                               sensor, START, END)
            await conn.copy_records_to_table(
                "environment", records=rows,
                columns=["sensor", "ts", "temperature", "humidity", "pressure"],
            )
    finally:
        await conn.close()
    print(f"Zapisano {len(rows)} odczytów jako sensor='{sensor}'")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=20260110)
    ap.add_argument("--sensor", default="bme280-sim")
    ap.add_argument("--dry-run", action="store_true", help="tylko statystyki, bez zapisu do bazy")
    args = ap.parse_args()

    rows = generate(args.seed, args.sensor)
    summarize(rows)
    if not args.dry_run:
        asyncio.run(save(rows, args.sensor))


if __name__ == "__main__":
    main()
