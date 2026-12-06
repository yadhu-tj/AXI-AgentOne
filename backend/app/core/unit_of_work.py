import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import wraps

from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError


def retry_transaction[**P, T](
    operation: Callable[P, Awaitable[T]],
) -> Callable[P, Awaitable[T]]:
    """Replay a complete database-only operation after an explicit PostgreSQL abort."""

    @wraps(operation)
    async def run(*args: P.args, **kwargs: P.kwargs) -> T:
        for attempt in range(3):
            try:
                return await operation(*args, **kwargs)
            except DBAPIError as error:
                state = getattr(error.orig, "sqlstate", None)
                if error.connection_invalidated or state not in {
                    "40001",
                    "40P01",
                    "55P03",
                }:
                    raise
                if attempt == 2:
                    raise AppError(
                        503,
                        "TRANSACTION_RETRY_EXHAUSTED",
                        "The operation could not complete because of concurrent updates.",
                        retryable=True,
                    ) from None
                await asyncio.sleep(0.025 * (2**attempt))
        raise AssertionError("Unreachable retry state")

    return run


@asynccontextmanager
async def unit_of_work(
    sessions: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with sessions.begin() as session:
        yield session
