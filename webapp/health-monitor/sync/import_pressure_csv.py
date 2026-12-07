"""
Import pomiarów ciśnienia tętniczego z pliku CSV (eksport tabeli z Notion).

Format pliku (nagłówek dokładnie taki, przecinki):
    Date,Hour,SYS,DIA,PUL,Notes
    2026-01-08,10:00:00,117,59,62,
    2026-02-24,09:24:00,131,74,102,"pompki, herbata, śniadanie"

- Date: YYYY-MM-DD, Hour: HH:MM albo HH:MM:SS — czas lokalny (Europe/Warsaw)
- SYS/DIA: ciśnienie skurczowe/rozkurczowe [mmHg], PUL: tętno [/min]
- Notes: opcjonalna notatka (np. kawa, drzemka)

Uruchamiane ręcznie:
    docker compose run --rm sync python import_pressure_csv.py /data/pressure_imports/pressure_05_04_26.csv

Idempotentne: pomiar z tym samym znacznikiem czasu jest aktualizowany,
a nie dodawany drugi raz.
"""

import asyncio
import csv
import logging
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import asyncpg

import garmin_sync  # reużywamy DB_URL

log = logging.getLogger("import_pressure_csv")
TZ = ZoneInfo("Europe/Warsaw")


def _parse_csv(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            try:
                hour = r["Hour"].strip()
                fmt = "%Y-%m-%d %H:%M:%S" if hour.count(":") == 2 else "%Y-%m-%d %H:%M"
                measured_at = datetime.strptime(f'{r["Date"].strip()} {hour}', fmt).replace(tzinfo=TZ)
                sys_, dia = int(r["SYS"]), int(r["DIA"])
                pulse = int(r["PUL"]) if r.get("PUL", "").strip() else None
            except (KeyError, ValueError) as e:
                log.warning("Pomijam wiersz — błąd parsowania: %s (%s)", r, e)
                continue
            rows.append({
                "measured_at": measured_at,
                "sys": sys_,
                "dia": dia,
                "pulse": pulse,
                "notes": (r.get("Notes") or "").strip() or None,
            })
    return rows


async def import_csv(path: Path):
    rows = _parse_csv(path)
    if not rows:
        log.error("Brak poprawnych wierszy w %s", path)
        return

    conn = await asyncpg.connect(garmin_sync.DB_URL)
    try:
        inserted = updated = 0
        async with conn.transaction():
            for r in rows:
                existing = await conn.fetchval(
                    "SELECT id FROM blood_pressure WHERE measured_at = $1", r["measured_at"]
                )
                if existing:
                    await conn.execute(
                        "UPDATE blood_pressure SET sys = $2, dia = $3, pulse = $4, notes = $5 WHERE id = $1",
                        existing, r["sys"], r["dia"], r["pulse"], r["notes"],
                    )
                    updated += 1
                else:
                    await conn.execute(
                        """INSERT INTO blood_pressure (measured_at, sys, dia, pulse, notes)
                           VALUES ($1, $2, $3, $4, $5)""",
                        r["measured_at"], r["sys"], r["dia"], r["pulse"], r["notes"],
                    )
                    inserted += 1
        log.info("Dodano %d, zaktualizowano %d pomiarów ciśnienia z %s", inserted, updated, path.name)
    finally:
        await conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s  %(message)s")
    if len(sys.argv) != 2:
        print("Użycie: python import_pressure_csv.py <plik.csv>")
        sys.exit(1)
    asyncio.run(import_csv(Path(sys.argv[1])))
