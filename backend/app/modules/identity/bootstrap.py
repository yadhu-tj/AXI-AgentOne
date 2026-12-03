import asyncio
from getpass import getpass
from uuid import uuid4

from sqlalchemy import select

from app.core.config import Settings
from app.core.database import Database
from app.core.unit_of_work import retry_transaction, unit_of_work
from app.modules import models  # noqa: F401
from app.modules.audit.models import AuditLog
from app.modules.identity.authorization import lock_account_changes
from app.modules.identity.models import User
from app.modules.identity.security import hash_password
from app.modules.identity.service import normalize_email


@retry_transaction
async def bootstrap_admin(database: Database, email: str, password: str) -> bool:
    email = normalize_email(email)
    if not (
        3 <= len(email) <= 255 and "@" in email and not any(c.isspace() for c in email)
    ):
        raise ValueError("Enter a valid administrator email.")
    if not 12 <= len(password) <= 1024:
        raise ValueError("Use a password between 12 and 1024 characters.")
    password_hash = await hash_password(password)
    async with unit_of_work(database.sessions) as session:
        # Serialize first-admin checks across bootstrap processes.
        await lock_account_changes(session)
        if await session.scalar(select(User.id).where(User.role == "ADMIN").limit(1)):
            return False
        user = User(email=email, password_hash=password_hash, role="ADMIN")
        session.add(user)
        await session.flush()
        session.add(
            AuditLog(
                action="ADMIN_BOOTSTRAPPED",
                entity_type="user",
                entity_id=user.id,
                source="SYSTEM",
                new_values={"role": "ADMIN"},
                request_id=uuid4(),
            )
        )
        return True


async def run(email: str, password: str) -> None:
    database = Database(Settings())
    try:
        created = await bootstrap_admin(database, email, password)
    finally:
        await database.engine.dispose()
    if not created:
        raise SystemExit("An administrator already exists.")
    print("Administrator created.")


def main() -> None:
    email = input("Administrator email: ")
    password = getpass("Password: ")
    if password != getpass("Repeat password: "):
        raise SystemExit("The passwords differ.")
    try:
        asyncio.run(run(email, password))
    except ValueError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
