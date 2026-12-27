"""Answers of the assistant stay after their recording, and what people have learned from them"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "kept_analyses",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column("recording", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        sa.Column("signals", sa.JSON(), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("ruled_out", sa.JSON(), nullable=False),
        sa.Column("outcome", sa.String(length=10), nullable=False),
        sa.Column("case_id", sa.String(length=32), nullable=True),
        sa.Column("cause", sa.Integer(), nullable=True),
        sa.Column("outdated", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kept_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name="fk_kept_analysis_workspace",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_kept_analysis_user"),
        sa.PrimaryKeyConstraint("id"),
    )  # fmt: skip
    op.create_index("ix_kept_analysis_list", "kept_analyses", ["workspace_id", "created_at"])
    op.create_index(op.f("ix_kept_analyses_case_id"), "kept_analyses", ["case_id"])
    op.create_table(
        "case_sightings",
        sa.Column("knowledge_id", sa.String(length=32), nullable=False),
        sa.Column("file", sa.String(length=64), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["knowledge_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("knowledge_id", "file"),
    )
    op.create_index(op.f("ix_case_sightings_measurement_id"), "case_sightings", ["measurement_id"])
    op.add_column("analyses", sa.Column("outcome", sa.String(length=10), nullable=True))
    op.add_column("analyses", sa.Column("case_id", sa.String(length=32), nullable=True))
    op.add_column("analyses", sa.Column("cause", sa.Integer(), nullable=True))
    op.create_index(op.f("ix_analyses_case_id"), "analyses", ["case_id"])
    op.add_column(
        "knowledge",
        sa.Column("start_here", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    _answers()
    _sightings()


def _answers() -> None:
    """What was said about the answers that are there already. For which of them there is a case
    is not known."""
    analyses = sa.table(
        "analyses", sa.column("id"), sa.column("test_id"), sa.column("outcome"),
        sa.column("result", sa.JSON), sa.column("ruled_out", sa.JSON),
    )  # fmt: skip
    db = op.get_bind()
    of = sa.select(analyses.c.id, analyses.c.result, analyses.c.ruled_out)
    for i, result, ruled_out in db.execute(of.where(analyses.c.test_id.is_(None))).all():
        if not result:
            continue
        causes = result.get("causes") or []
        wrong = causes and all(str(n) in (ruled_out or {}) for n in range(len(causes)))
        outcome = "wrong" if wrong else "open" if causes else "settled"
        db.execute(sa.update(analyses).where(analyses.c.id == i).values(outcome=outcome))


def _sightings() -> None:
    """The known problems that the automatic checks have found until now"""
    db = op.get_bind()
    results = sa.table(
        "check_results", sa.column("measurement_id"), sa.column("items", sa.JSON),
        sa.column("checked_at", sa.DateTime(timezone=True)),
    )  # fmt: skip
    files = sa.table(
        "measurements", sa.column("id"), sa.column("filename"), sa.column("fingerprint")
    )
    sightings = sa.table(
        "case_sightings", sa.column("knowledge_id"), sa.column("file"),
        sa.column("measurement_id"), sa.column("filename"), sa.column("total"),
        sa.column("seen_at", sa.DateTime(timezone=True)),
    )  # fmt: skip
    known = set(db.scalars(sa.select(sa.table("knowledge", sa.column("id")).c.id)))
    rows = {}
    for mid, items, at, filename, checksum in db.execute(
        sa.select(results, files.c.filename, files.c.fingerprint)
        .join(files, files.c.id == results.c.measurement_id)
        .where(results.c.checked_at.is_not(None))
    ).all():
        for x in items or ():
            for case in x.get("found", ()) if x.get("kind") == "cases" else ():
                if case["id"] in known:
                    rows[case["id"], checksum or mid] = {
                        "knowledge_id": case["id"], "file": checksum or mid, "measurement_id": mid,
                        "filename": filename, "total": case["total"], "seen_at": at,
                    }  # fmt: skip
    if rows:
        db.execute(sa.insert(sightings), list(rows.values()))


def downgrade() -> None:
    op.drop_column("knowledge", "start_here")
    op.drop_index(op.f("ix_analyses_case_id"), table_name="analyses")
    for name in ("cause", "case_id", "outcome"):
        op.drop_column("analyses", name)
    op.drop_index(op.f("ix_case_sightings_measurement_id"), table_name="case_sightings")
    op.drop_table("case_sightings")
    op.drop_index(op.f("ix_kept_analyses_case_id"), table_name="kept_analyses")
    op.drop_index("ix_kept_analysis_list", table_name="kept_analyses")
    op.drop_table("kept_analyses")
