"""Tables with one row for each day, to which several processes add"""

from datetime import date

from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.domain.models import Base, UsageDay, utcnow


def today() -> date:
    return utcnow().date()


def save(s: Session, rows: list[dict], change, table: type[Base] = UsageDay) -> None:
    """Several processes can add the row of a day at the same time."""
    if rows:
        dialect = postgresql if s.get_bind().dialect.name == "postgresql" else sqlite
        insert = dialect.insert(table).values(rows)
        key = [x.name for x in inspect(table).primary_key]
        s.execute(insert.on_conflict_do_update(index_elements=key, set_=change(insert)))
