import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import exists, select

from app.core.config import Settings
from app.core.database import Database
from app.core.unit_of_work import retry_transaction, unit_of_work
from app.modules import models  # noqa: F401
from app.modules.axi.models import AxiSession
from app.modules.pending_actions.models import PendingAction
from app.modules.pending_actions.service import expire_if_due, pending_for_session

BATCH_SIZE = 50


@retry_transaction
async def expire_batch(database: Database) -> int:
    request_id = uuid4()
    async with unit_of_work(database.sessions) as session:
        sessions = list(
            await session.scalars(
                select(AxiSession.id)
                .where(
                    exists().where(
                        PendingAction.session_id == AxiSession.id,
                        PendingAction.status == "PENDING",
                        PendingAction.expires_at <= datetime.now(UTC),
                    )
                )
                .order_by(AxiSession.id)
                .limit(BATCH_SIZE)
                .with_for_update(skip_locked=True)
            )
        )
        expired = 0
        for session_id in sessions:
            action = await pending_for_session(session, session_id)
            if action is not None and expire_if_due(session, action, request_id):
                expired += 1
        return expired


async def main() -> None:
    database = Database(Settings())
    total = 0
    try:
        while True:
            expired = await expire_batch(database)
            total += expired
            if expired < BATCH_SIZE:
                break
        print(f"Expired {total} AXI proposals.")
    finally:
        await database.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
