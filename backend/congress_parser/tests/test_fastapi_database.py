import asyncio

import pytest

from congress_fastapi.db import postgres


class FakeDatabase:
    created = 0
    failures = 0

    def __init__(self, url):
        type(self).created += 1
        self.is_connected = False

    async def connect(self):
        await asyncio.sleep(0.01)
        if type(self).failures:
            type(self).failures -= 1
            raise ConnectionError("Postgres is unreachable")
        self.is_connected = True


@pytest.fixture
def fake_database(monkeypatch):
    monkeypatch.setattr(postgres, "Database", FakeDatabase)
    monkeypatch.setattr(postgres, "database", None)
    monkeypatch.setattr(FakeDatabase, "created", 0)
    monkeypatch.setattr(FakeDatabase, "failures", 0)
    return FakeDatabase


def test_simultaneous_first_requests_share_a_connected_database(fake_database):
    async def request():
        database = await postgres.get_database()
        return database, database.is_connected

    async def run():
        return await asyncio.gather(*(request() for _ in range(5)))

    results = asyncio.run(run())

    assert all(connected for _, connected in results)
    assert len({id(database) for database, _ in results}) == 1
    assert fake_database.created == 1


def test_connects_again_after_a_failed_connection(fake_database):
    fake_database.failures = 1

    async def run():
        with pytest.raises(ConnectionError):
            await postgres.get_database()
        return await postgres.get_database()

    assert asyncio.run(run()).is_connected


def test_does_not_print_the_database_url(fake_database, capsys):
    asyncio.run(postgres.get_database())

    assert postgres.DATABASE_URL not in capsys.readouterr().out
