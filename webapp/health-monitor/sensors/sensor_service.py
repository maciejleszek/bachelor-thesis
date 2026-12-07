"""
Usługa sensors — odczyt BME280 co 60 s i zapis do tabeli environment.

Przy braku połączenia z bazą odczyty trafiają do bufora w pamięci
(ograniczonego do SENSOR_BUFFER_MAX, domyślnie 7 dni) i są dopisywane
przy pierwszym udanym połączeniu.
"""

import asyncio
import logging
import os
from collections import deque
from datetime import datetime, timezone

import asyncpg
from dotenv import load_dotenv

from bme280 import BME280

load_dotenv()
log = logging.getLogger("sensors")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s  %(message)s")

DB_URL = os.getenv("DATABASE_URL", "postgresql://health:changeme@localhost:5432/health")
SENSOR_NAME = os.getenv("SENSOR_NAME", "bme280")
I2C_BUS = int(os.getenv("I2C_BUS", "1"))
I2C_ADDRESS = int(os.getenv("I2C_ADDRESS", "0x76"), 16)
INTERVAL_S = int(os.getenv("SENSOR_INTERVAL_S", "60"))
BUFFER_MAX = int(os.getenv("SENSOR_BUFFER_MAX", str(7 * 24 * 60)))
REINIT_AFTER = 5  # tyle kolejnych błędów odczytu, po których czujnik jest inicjalizowany od nowa

UPSERT = """
    INSERT INTO environment (sensor, ts, temperature, humidity, pressure)
    VALUES ($1, $2, $3, $4, $5)
    ON CONFLICT (sensor, ts) DO UPDATE SET
        temperature = EXCLUDED.temperature,
        humidity    = EXCLUDED.humidity,
        pressure    = EXCLUDED.pressure
"""


def _round(v, nd):
    return None if v is None else round(v, nd)


async def flush(buffer: deque) -> None:
    """Zapisuje cały bufor jedną transakcją; przy błędzie bufor zostaje nietknięty."""
    conn = await asyncpg.connect(DB_URL, timeout=10)
    try:
        async with conn.transaction():
            await conn.executemany(UPSERT, list(buffer))
        log.info("Zapisano %d odczyt(ów)", len(buffer))
        buffer.clear()
    finally:
        await conn.close()


async def main():
    sensor = BME280(bus=I2C_BUS, address=I2C_ADDRESS)
    log.info("BME280 na /dev/i2c-%d, adres 0x%02X, odczyt co %d s", I2C_BUS, I2C_ADDRESS, INTERVAL_S)
    buffer: deque = deque(maxlen=BUFFER_MAX)
    errors = 0

    while True:
        # Pomiar wyrównany do pełnej minuty, żeby znaczniki czasu były równe
        now = datetime.now(timezone.utc)
        await asyncio.sleep(INTERVAL_S - (now.timestamp() % INTERVAL_S))
        ts = datetime.now(timezone.utc).replace(microsecond=0)

        try:
            r = await asyncio.to_thread(sensor.read)
            errors = 0
        except (OSError, RuntimeError) as e:
            errors += 1
            log.error("Błąd odczytu I²C (%d z rzędu): %s", errors, e)
            if errors >= REINIT_AFTER:
                # Np. chwilowy zanik zasilania czujnika kasuje jego konfigurację —
                # ponowna inicjalizacja wczytuje kalibrację i ustawienia od nowa
                try:
                    sensor.close()
                    sensor = BME280(bus=I2C_BUS, address=I2C_ADDRESS)
                    log.info("Ponownie zainicjalizowano BME280")
                    errors = 0
                except (OSError, RuntimeError) as e2:
                    log.error("Ponowna inicjalizacja nieudana: %s", e2)
            continue

        buffer.append((SENSOR_NAME, ts, _round(r["temperature"], 1),
                       _round(r["humidity"], 1), _round(r["pressure"], 1)))
        try:
            await flush(buffer)
        except (OSError, asyncpg.PostgresError, asyncio.TimeoutError) as e:
            log.warning("Baza niedostępna (%s) — w buforze %d/%d odczytów", e, len(buffer), BUFFER_MAX)


if __name__ == "__main__":
    asyncio.run(main())
