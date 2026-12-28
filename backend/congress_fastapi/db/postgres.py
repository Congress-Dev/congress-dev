import asyncio
import os

from databases import Database

DATABASE_URL = f"postgresql://{os.getenv('db_user')}:{os.getenv('db_pass')}@{os.getenv('db_host')}/{os.getenv('db_table')}"

database = None
_connect_lock = asyncio.Lock()


async def get_database() -> Database:
    """
    Connects to Postgres and returns a database object
    """
    global database
    if database is None:
        async with _connect_lock:
            # Another request may have connected while this one waited
            if database is None:
                new_database = Database(DATABASE_URL)
                await new_database.connect()
                # Only share it once connected, so that no request gets an
                # unusable database and a failed connection is tried again
                database = new_database
    return database
