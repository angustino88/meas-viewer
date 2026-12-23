"""checksum algorithms with a name, and the signals that use them

A formula belonged to one signal before. Now it gets a name, and can be used for many.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

NEW = ("algorithms", "uses")


def _table(*columns: str) -> sa.TableClause:
    return sa.table("check_names", sa.column("owner"), *(sa.column(x, sa.JSON()) for x in columns))


def upgrade() -> None:
    for name in NEW:
        op.add_column(
            "check_names", sa.Column(name, sa.JSON(), nullable=False, server_default="[]")
        )
    table, connection = _table("formulas", *NEW), op.get_bind()
    for row in connection.execute(sa.select(table)).all():
        names: dict[str, str] = {}  # formula -> name
        uses = []
        for message, signal, formula in row.formulas:
            if formula not in names:
                base, number = signal.strip("*?_") or "Checksum", 2
                name = base
                # The first two are names of standard algorithms.
                while name.casefold() in {"sum", "xor", *(x.casefold() for x in names.values())}:
                    name, number = f"{base} {number}", number + 1
                names[formula] = name
            place = {"message": message, "signal": signal, "algorithm": names[formula]}
            uses.append({**place, "values": {}, "first": None, "last": None})
        algorithms = [{"name": name, "formula": text} for text, name in names.items()]
        connection.execute(
            sa.update(table)
            .where(table.c.owner == row.owner)
            .values(algorithms=algorithms, uses=uses)
        )
    op.drop_column("check_names", "formulas")


def downgrade() -> None:
    op.add_column(
        "check_names", sa.Column("formulas", sa.JSON(), nullable=False, server_default="[]")
    )
    table, connection = _table("formulas", *NEW), op.get_bind()
    for row in connection.execute(sa.select(table)).all():
        # The standard ones and those with values of their own cannot be kept.
        texts = {x["name"]: x["formula"] for x in row.algorithms}
        formulas = [
            [x["message"], x["signal"], texts[x["algorithm"]]]
            for x in row.uses
            if x["algorithm"] in texts and x["first"] is None and x["last"] is None
            if not x["values"] and "\n" not in texts[x["algorithm"]]
        ]
        connection.execute(
            sa.update(table).where(table.c.owner == row.owner).values(formulas=formulas)
        )
    for name in NEW:
        op.drop_column("check_names", name)
