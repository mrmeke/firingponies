from alembic import context

from firingponies.db import get_engine
from firingponies.orm import Base

target_metadata = Base.metadata

if context.is_offline_mode():
    raise SystemExit("offline migrations are not supported")

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
