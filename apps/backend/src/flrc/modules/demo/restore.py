"""Replace the live demo database with a copy of the pristine one (ADR-083).

Both databases live on one PostgreSQL server, so the server itself makes the
copy. The copy is finished first and then trades names with the live database
in one transaction: whatever fails or crashes, a complete live database exists.
"""

from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

# Every statement normally takes well under a second. The limit keeps a stuck
# reset shorter than its Redis lock.
STATEMENT_TIMEOUT_SECONDS = 60


def scratch_names(live: str) -> tuple[str, str]:
    """The names a reset uses, and may drop, while it runs: the new copy, the replaced database."""
    return f"{live}_next", f"{live}_previous"


async def replace_with_copy(live_url: str, golden_url: str) -> None:
    """Put a fresh copy of the database at `golden_url` in place of the one at `live_url`.

    The replaced database stays under its scratch name until `drop_replaced`,
    so the caller can end every session that belongs to it first. PostgreSQL
    refuses to copy a database while anyone is connected to it, so nothing may
    keep a connection to the pristine one.
    """
    live, golden = str(make_url(live_url).database), str(make_url(golden_url).database)
    engine = _maintenance_engine(live_url)
    quote = engine.dialect.identifier_preparer.quote_identifier
    current = quote(live)
    following, previous = (quote(name) for name in scratch_names(live))
    try:
        async with _autocommit(engine).connect() as connection:
            # Leftovers of a run that stopped halfway.
            for name in (following, previous):
                await connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
            await connection.execute(text(f"CREATE DATABASE {following} TEMPLATE {quote(golden)}"))
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name"
                ),
                {"name": live},
            )
            await connection.execute(text(f"ALTER DATABASE {current} RENAME TO {previous}"))
            await connection.execute(text(f"ALTER DATABASE {following} RENAME TO {current}"))
    finally:
        await engine.dispose()


async def drop_replaced(live_url: str) -> None:
    """Delete the database that `replace_with_copy` took out of use."""
    engine = _maintenance_engine(live_url)
    quote = engine.dialect.identifier_preparer.quote_identifier
    _, previous = scratch_names(str(make_url(live_url).database))
    try:
        async with _autocommit(engine).connect() as connection:
            await connection.execute(
                text(f"DROP DATABASE IF EXISTS {quote(previous)} WITH (FORCE)")
            )
    finally:
        await engine.dispose()


def _maintenance_engine(live_url: str) -> AsyncEngine:
    """A database cannot be renamed or dropped from a connection to itself."""
    return create_async_engine(
        make_url(live_url).set(database="postgres"),
        poolclass=NullPool,
        connect_args={"command_timeout": STATEMENT_TIMEOUT_SECONDS},
    )


def _autocommit(engine: AsyncEngine) -> AsyncEngine:
    """CREATE and DROP DATABASE refuse to run inside a transaction."""
    return engine.execution_options(isolation_level="AUTOCOMMIT")
