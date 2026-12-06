import pytest
from sqlalchemy.exc import DBAPIError

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction


class DatabaseFailure(Exception):
    def __init__(self, sqlstate: str):
        self.sqlstate = sqlstate


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("sqlstate", "invalidated", "expected_attempts"),
    [
        ("40001", False, 3),
        ("40P01", False, 3),
        ("55P03", False, 3),
        ("57014", False, 1),
        ("23505", False, 1),
        ("08006", True, 1),
        ("40001", True, 1),
    ],
)
async def test_retry_bounds_and_unknown_commit_outcomes(
    sqlstate, invalidated, expected_attempts
):
    attempts = 0

    @retry_transaction
    async def write():
        nonlocal attempts
        attempts += 1
        raise DBAPIError(
            None, None, DatabaseFailure(sqlstate), connection_invalidated=invalidated
        )

    if expected_attempts == 3:
        with pytest.raises(AppError) as failure:
            await write()
        assert failure.value.status_code == 503
        assert failure.value.retryable
    else:
        with pytest.raises(DBAPIError):
            await write()
    assert attempts == expected_attempts
