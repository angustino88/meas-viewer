from alembic import context

from app.core.db import get_engine
from app.domain.models import Base
from app.storage.check import check_mounted, check_new_database

check_new_database()
check_mounted()

with get_engine().connect() as connection:
    if connection.dialect.name == "sqlite":
        # It changes a table by making a new one. Without this, deleting the old one would also
        # delete all rows in other tables that belong to it.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
