"""
Testy API na prawdziwym PostgreSQL. Przed sesją tworzona jest od zera baza
health_test i wykonywany init.sql — ten sam skrypt, którym inicjalizowana jest
baza produkcyjna, więc testy sprawdzają też schemat, ograniczenia i widoki.
Przed każdym testem tabele są czyszczone.
"""

import asyncio
import os
import sys
from pathlib import Path

import asyncpg
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

ADMIN_URL = os.getenv("ADMIN_DATABASE_URL")
TEST_URL = os.getenv("TEST_DATABASE_URL")
if TEST_URL:
    # main.py czyta DATABASE_URL przy imporcie
    os.environ["DATABASE_URL"] = TEST_URL

TABLES = "surveys, daily_metrics, blood_pressure, activities, environment, sync_log"


async def _recreate_test_db():
    conn = await asyncpg.connect(ADMIN_URL)
    try:
        await conn.execute("DROP DATABASE IF EXISTS health_test WITH (FORCE)")
        await conn.execute("CREATE DATABASE health_test")
    finally:
        await conn.close()
    conn = await asyncpg.connect(TEST_URL)
    try:
        await conn.execute((BACKEND / "init.sql").read_text(encoding="utf-8"))
    finally:
        await conn.close()


class Db:
    """Synchroniczny dostęp do bazy testowej z poziomu testu (osobne połączenie niż aplikacja)."""

    async def _run(self, method, sql, args):
        conn = await asyncpg.connect(TEST_URL)
        try:
            return await getattr(conn, method)(sql, *args)
        finally:
            await conn.close()

    def execute(self, sql, *args):
        return asyncio.run(self._run("execute", sql, args))

    def executemany(self, sql, rows):
        return asyncio.run(self._run("executemany", sql, (rows,)))

    def fetch(self, sql, *args):
        return [dict(r) for r in asyncio.run(self._run("fetch", sql, args))]


@pytest.fixture(scope="session")
def client():
    if not (ADMIN_URL and TEST_URL):
        pytest.skip("Brak ADMIN_DATABASE_URL/TEST_DATABASE_URL — uruchom przez: docker compose run --rm tests")
    asyncio.run(_recreate_test_db())
    from fastapi.testclient import TestClient
    import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def db(client):
    d = Db()
    d.execute(f"TRUNCATE {TABLES} RESTART IDENTITY")
    return d
