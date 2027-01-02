"""initial schema"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "ai_usage_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("token", sa.String(length=8), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("questions", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("uncounted", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.BigInteger(), nullable=False),
        sa.Column("answer_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cost", sa.BigInteger(), nullable=False),
        sa.Column("seconds", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("day", "user_id", "kind", "model", "token", "team_id"),
    )
    op.create_index(op.f("ix_ai_usage_days_team_id"), "ai_usage_days", ["team_id"], unique=False)
    op.create_table(
        "check_names",
        sa.Column("workspace", sa.String(length=32), nullable=False),
        sa.Column("counters", sa.JSON(), nullable=False),
        sa.Column("checksums", sa.JSON(), nullable=False),
        sa.Column("algorithms", sa.JSON(), nullable=False),
        sa.Column("uses", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("workspace"),
    )
    op.create_table(
        "feedback_numbers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "hub_policies",
        sa.Column("tenant", sa.String(length=36), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("terms", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("experts", sa.JSON(), server_default="[]", nullable=False),
        sa.PrimaryKeyConstraint("tenant"),
    )
    op.create_table(
        "live_sessions",
        sa.Column("room", sa.String(length=32), nullable=False),
        sa.Column("leader", sa.String(length=32), nullable=False),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("called", sa.BigInteger(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("room"),
    )
    op.create_table(
        "login_nonces",
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("digest"),
    )
    op.create_table(
        "signal_links",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("owner", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("group_name", sa.String(length=255), nullable=False),
        sa.Column("source", sa.String(length=255), nullable=False),
        sa.Column("other_name", sa.String(length=512), nullable=False),
        sa.Column("other_group", sa.String(length=255), nullable=False),
        sa.Column("other_source", sa.String(length=255), nullable=False),
        sa.Column("states", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_signal_links_owner"), "signal_links", ["owner"], unique=False)
    op.create_table(
        "usage_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("uploads", sa.Integer(), nullable=False),
        sa.Column("recordings", sa.Integer(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.PrimaryKeyConstraint("day", "workspace_id"),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("object_id", sa.String(length=36), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("admin", sa.Boolean(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("no_mail", sa.JSON(), nullable=True),
        sa.Column("ai_own", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "object_id", name="uq_user_identity"),
    )
    op.create_table(
        "vehicle_setups",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("owner", sa.String(length=32), nullable=False),
        sa.Column("signals", sa.JSON(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_vehicle_setups_owner"), "vehicle_setups", ["owner"], unique=False)
    op.create_table(
        "feedback",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("page", sa.String(length=500), nullable=False),
        sa.Column("about", sa.String(length=500), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("priority", sa.String(length=8), nullable=False),
        sa.Column("assigned_to_id", sa.String(length=32), nullable=True),
        sa.Column("unseen", sa.Boolean(), nullable=False),
        sa.Column("waiting", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assigned_to_id"], ["users.id"], name="fk_feedback_assigned_to"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_feedback_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("number"),
    )
    op.create_index(op.f("ix_feedback_state"), "feedback", ["state"], unique=False)
    op.create_index(op.f("ix_feedback_user_id"), "feedback", ["user_id"], unique=False)
    op.create_table(
        "live_people",
        sa.Column("room", sa.String(length=32), nullable=False),
        sa.Column("client", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("following", sa.Boolean(), nullable=False),
        sa.Column("pointer", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("mark", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["room"], ["live_sessions.room"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("room", "client"),
    )
    op.create_index(op.f("ix_live_people_user_id"), "live_people", ["user_id"], unique=False)
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("topic", sa.String(length=16), nullable=False),
        sa.Column("about", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("link", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mail", sa.String(length=8), nullable=False),
        sa.Column("mail_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mail_tries", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_notification_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_notifications_about"), "notifications", ["about"], unique=False)
    op.create_index("ix_notifications_mail", "notifications", ["mail", "mail_at"], unique=False)
    op.create_index(
        "ix_notifications_user", "notifications", ["user_id", "created_at"], unique=False
    )
    op.create_table(
        "role_changes",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("admin", sa.Boolean(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_role_change_by"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_role_change_user"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_role_changes_at"), "role_changes", ["at"], unique=False)
    op.create_table(
        "saved_searches",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("owner_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name="fk_saved_search_owner"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_saved_searches_owner_id"), "saved_searches", ["owner_id"], unique=False
    )
    op.create_table(
        "user_sessions",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("token_hash"),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("key", sa.String(length=32), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "key"),
    )
    op.create_table(
        "teams",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("about", sa.String(length=200), nullable=False),
        sa.Column("cost_center", sa.String(length=40), nullable=False),
        sa.Column("quota_bytes", sa.BigInteger(), nullable=False),
        sa.Column("ai_way", sa.String(length=8), nullable=True),
        sa.Column("ai_token", sa.Text(), nullable=False),
        sa.Column("ai_ending", sa.String(length=8), nullable=False),
        sa.Column("ai_address", sa.Text(), nullable=False),
        sa.Column("ai_model", sa.String(length=200), nullable=False),
        sa.Column("ai_refused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("most", sa.BigInteger(), nullable=True),
        sa.Column("most_ai", sa.BigInteger(), nullable=True),
        sa.Column("told_cost", sa.String(length=12), nullable=False),
        sa.Column("told_storage", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "team_changes",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("what", sa.String(length=12), nullable=False),
        sa.Column("before", sa.String(length=80), nullable=False),
        sa.Column("after", sa.String(length=80), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_team_change_by"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_team_change_team"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_team_changes_team_id"), "team_changes", ["team_id"], unique=False)
    op.create_table(
        "team_members",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("role", sa.String(length=8), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_team_member_team"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_team_member_user"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_team_members_team_id"), "team_members", ["team_id"], unique=False)
    op.create_index(op.f("ix_team_members_user_id"), "team_members", ["user_id"], unique=False)
    op.create_index(
        "uq_team_member_now",
        "team_members",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("until IS NULL"),
        postgresql_where=sa.text("until IS NULL"),
    )
    op.create_table(
        "team_proxies",
        sa.Column("manager_id", sa.String(length=32), nullable=False),
        sa.Column("proxy_id", sa.String(length=32), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["manager_id"], ["users.id"], name="fk_team_proxy_manager", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["proxy_id"], ["users.id"], name="fk_team_proxy_proxy", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_team_proxy_team"),
        sa.PrimaryKeyConstraint("manager_id"),
    )
    op.create_index(op.f("ix_team_proxies_proxy_id"), "team_proxies", ["proxy_id"], unique=False)
    op.create_index(op.f("ix_team_proxies_team_id"), "team_proxies", ["team_id"], unique=False)
    op.create_table(
        "team_requests",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=True),
        sa.Column("month", sa.Date(), nullable=True),
        sa.Column("team_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("about", sa.String(length=200), nullable=False),
        sa.Column("cost_center", sa.String(length=40), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("unseen", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by_id", sa.String(length=32), nullable=True),
        sa.Column("decided_for_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["decided_by_id"], ["users.id"], name="fk_team_request_decided_by"),
        sa.ForeignKeyConstraint(
            ["decided_for_id"], ["users.id"], name="fk_team_request_decided_for"
        ),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_team_request_team"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_team_request_user", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_team_requests_state"), "team_requests", ["state"], unique=False)
    op.create_index(op.f("ix_team_requests_team_id"), "team_requests", ["team_id"], unique=False)
    op.create_index(op.f("ix_team_requests_user_id"), "team_requests", ["user_id"], unique=False)
    op.create_index(
        "uq_team_request_waiting",
        "team_requests",
        ["user_id", "kind"],
        unique=True,
        sqlite_where=sa.text("state = 'waiting'"),
        postgresql_where=sa.text("state = 'waiting'"),
    )
    op.create_table(
        "billed_months",
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("month"),
    )
    op.create_table(
        "bills",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("cost_center", sa.String(length=40), nullable=False),
        sa.Column("lines", sa.JSON(), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("object_until", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("charged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("charged_by_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["charged_by_id"], ["users.id"], name="fk_bill_charged_by"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_bill_team"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("team_id", "month", name="uq_bill_month"),
    )
    op.create_index(op.f("ix_bills_month"), "bills", ["month"], unique=False)
    op.create_index(op.f("ix_bills_team_id"), "bills", ["team_id"], unique=False)
    op.create_table(
        "model_prices",
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("sent", sa.BigInteger(), nullable=False),
        sa.Column("received", sa.BigInteger(), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_model_price_by"),
        sa.PrimaryKeyConstraint("model"),
    )
    op.create_table(
        "price_lists",
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("person", sa.BigInteger(), nullable=False),
        sa.Column("person_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage", sa.BigInteger(), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_price_list_by"),
        sa.PrimaryKeyConstraint("month"),
    )
    op.create_table(
        "team_days",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_team_day_team"),
        sa.PrimaryKeyConstraint("day", "team_id"),
    )
    op.create_table(
        "team_services",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("team_id", sa.String(length=32), nullable=False),
        sa.Column("text", sa.String(length=300), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("feedback", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_id", sa.String(length=32), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by_id", sa.String(length=32), nullable=True),
        sa.Column("decided_for_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], name="fk_team_service_created_by"),
        sa.ForeignKeyConstraint(["decided_by_id"], ["users.id"], name="fk_team_service_decided_by"),
        sa.ForeignKeyConstraint(
            ["decided_for_id"], ["users.id"], name="fk_team_service_decided_for"
        ),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_team_service_team"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_team_services_team_id"), "team_services", ["team_id"], unique=False)
    op.create_table(
        "bill_objections",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("bill_id", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("answered_by_id", sa.String(length=32), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["answered_by_id"], ["users.id"], name="fk_bill_objection_answered_by"
        ),
        sa.ForeignKeyConstraint(
            ["bill_id"], ["bills.id"], name="fk_bill_objection_bill", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_bill_objection_by"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_bill_objections_bill_id"), "bill_objections", ["bill_id"], unique=False
    )
    op.create_table(
        "workspaces",
        sa.Column("hub_context", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.String(length=32), nullable=True),
        sa.Column("team_id", sa.String(length=32), nullable=True),
        sa.Column("team_access", sa.String(length=4), nullable=False),
        sa.Column("created_by_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trashed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bus_check", sa.JSON(), nullable=True),
        sa.Column("domains", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("skills_off", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("link_key", sa.String(length=32), nullable=True),
        sa.Column("link_edit", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "(owner_id IS NULL) <> (team_id IS NULL)", name="ck_workspace_one_owner"
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], name="fk_workspace_created_by"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], name="fk_workspace_owner"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name="fk_workspace_team"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_workspaces_owner_id"), "workspaces", ["owner_id"], unique=False)
    op.create_index(op.f("ix_workspaces_team_id"), "workspaces", ["team_id"], unique=False)
    op.create_table(
        "access_requests",
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
    )
    op.create_index(
        op.f("ix_access_requests_user_id"), "access_requests", ["user_id"], unique=False
    )
    op.create_table(
        "access_tokens",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("session_hash", sa.String(length=64), nullable=True),
        sa.Column("service", sa.String(length=16), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column("ending", sa.String(length=8), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("site", sa.String(length=64), nullable=False),
        sa.Column("terms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_hash"], ["user_sessions.token_hash"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_access_tokens_session_hash"), "access_tokens", ["session_hash"], unique=False
    )
    op.create_index(op.f("ix_access_tokens_user_id"), "access_tokens", ["user_id"], unique=False)
    op.create_table(
        "ai_tokens",
        sa.Column("session_hash", sa.String(length=64), nullable=False),
        sa.Column("token", sa.Text(), nullable=False),
        sa.Column("ending", sa.String(length=8), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["session_hash"], ["user_sessions.token_hash"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("session_hash"),
    )
    op.create_table(
        "bus_databases",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("message_count", sa.Integer(), nullable=False),
        sa.Column("has_j1939", sa.Boolean(), nullable=False),
        sa.Column("clusters", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_database_workspace"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "checksum", name="uq_database_workspace_checksum"),
    )
    op.create_table(
        "checks",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_check_workspace"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_checks_workspace_id"), "checks", ["workspace_id"], unique=False)
    op.create_table(
        "code_links",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("project", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("signal_name", sa.String(length=512), nullable=False),
        sa.Column("group_name", sa.String(length=255), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_code_link_user"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name="fk_code_link_workspace", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "project", "name", "path", name="uq_code_link"),
    )
    op.create_table(
        "code_shares",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("project", sa.String(length=100), nullable=False),
        sa.Column("target_id", sa.String(length=32), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], name="fk_code_share_user"),
        sa.ForeignKeyConstraint(
            ["target_id"], ["workspaces.id"], name="fk_code_share_target", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name="fk_code_share_workspace", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "project", "target_id", name="uq_code_share"),
    )
    op.create_index(op.f("ix_code_shares_target_id"), "code_shares", ["target_id"], unique=False)
    op.create_table(
        "code_versions",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("project", sa.String(length=100), nullable=False),
        sa.Column("version", sa.String(length=100), nullable=False),
        sa.Column("ready", sa.Boolean(), nullable=False),
        sa.Column("files", sa.Integer(), nullable=False),
        sa.Column("lines", sa.Integer(), nullable=False),
        sa.Column("functions", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("skipped", sa.JSON(), nullable=False),
        sa.Column("added_by_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["added_by_id"], ["users.id"], name="fk_code_version_user"),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_code_version_workspace",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "project", "version", name="uq_code_version"),
    )
    op.create_table(
        "displays",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("standard", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_display_workspace"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_displays_workspace_id"), "displays", ["workspace_id"], unique=False)
    op.create_table(
        "feedback_comments",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("feedback_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["feedback_id"], ["feedback.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_feedback_comment_user"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_feedback_comments_feedback_id"), "feedback_comments", ["feedback_id"], unique=False
    )
    op.create_table(
        "folders",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("color", sa.String(length=8), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_folder_workspace"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_folders_workspace_id"), "folders", ["workspace_id"], unique=False)
    op.create_table(
        "knowledge",
        sa.Column("sharing", sa.String(length=12), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("checksum", sa.String(length=64), nullable=True),
        sa.Column("pages", sa.Integer(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("domain", sa.String(length=40), nullable=True),
        sa.Column("outdated", sa.Boolean(), nullable=False),
        sa.Column("start_here", sa.Boolean(), nullable=False),
        sa.Column("pattern", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("evidence", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("tries", sa.Integer(), nullable=False),
        sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lengths", sa.LargeBinary(), nullable=True),
        sa.Column("added_by_id", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["added_by_id"], ["users.id"], name="fk_knowledge_added_by"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name="fk_knowledge_workspace", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_knowledge_workspace_id"), "knowledge", ["workspace_id"], unique=False)
    op.create_table(
        "knowledge_extractions",
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("origin", sa.String(length=8), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.Column("compare", sa.String(length=8), nullable=True),
        sa.Column("asked_by", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("source"),
    )
    op.create_index(
        op.f("ix_knowledge_extractions_compare"), "knowledge_extractions", ["compare"], unique=False
    )
    op.create_index(
        op.f("ix_knowledge_extractions_workspace_id"),
        "knowledge_extractions",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "learned_signals",
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("meaning", sa.String(length=512), nullable=False),
        sa.Column("meaning_group", sa.String(length=255), nullable=False),
        sa.Column("meaning_unit", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("group_name", sa.String(length=255), nullable=False),
        sa.Column("source", sa.String(length=255), nullable=False),
        sa.Column("unit", sa.String(length=64), nullable=False),
        sa.Column("right", sa.Boolean(), nullable=False),
        sa.Column("origin", sa.String(length=8), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name="fk_learned_workspace", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("workspace_id", "user_id", "key"),
    )
    op.create_table(
        "names_files",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("dids", sa.Integer(), nullable=False),
        sa.Column("dtcs", sa.Integer(), nullable=False),
        sa.Column("ecus", sa.JSON(), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("layers", sa.JSON(), nullable=False),
        sa.Column("unread", sa.Integer(), nullable=False),
        sa.Column("choices", sa.JSON(), nullable=False),
        sa.Column("used_in", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_names_workspace"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "checksum", name="uq_names_workspace_checksum"),
    )
    op.create_table(
        "standard_tests",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("entries", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_standard_tests_workspace_id"), "standard_tests", ["workspace_id"], unique=False
    )
    op.create_table(
        "status_rules",
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("header", sa.String(length=64), nullable=False),
        sa.Column("column", sa.Text(), nullable=True),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "header"),
    )
    op.create_table(
        "workspace_members",
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("can_edit", sa.Boolean(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
    )
    op.create_index(
        op.f("ix_workspace_members_user_id"), "workspace_members", ["user_id"], unique=False
    )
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
    op.create_index(
        op.f("ix_case_sightings_measurement_id"), "case_sightings", ["measurement_id"], unique=False
    )
    op.create_table(
        "database_choices",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=True),
        sa.Column("recording_id", sa.String(length=32), nullable=False),
        sa.Column("recording", sa.String(length=255), nullable=False),
        sa.Column("database_id", sa.String(length=32), nullable=False),
        sa.Column("can_channel", sa.Integer(), nullable=False),
        sa.Column("j1939", sa.Boolean(), nullable=False),
        sa.Column("cluster", sa.String(length=255), nullable=False),
        sa.Column("matched_messages", sa.Integer(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["database_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], name="fk_choice_workspace"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_choices_recording_id"), "database_choices", ["recording_id"], unique=False
    )
    op.create_index(
        op.f("ix_database_choices_workspace_id"), "database_choices", ["workspace_id"], unique=False
    )
    op.create_table(
        "database_comments",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("before_id", sa.String(length=32), nullable=False),
        sa.Column("after_id", sa.String(length=32), nullable=False),
        sa.Column("before_cluster", sa.String(length=255), nullable=False),
        sa.Column("after_cluster", sa.String(length=255), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["after_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["before_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_database_comment_user"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_database_comment_files", "database_comments", ["before_id", "after_id"], unique=False
    )
    op.create_index(
        op.f("ix_database_comments_after_id"), "database_comments", ["after_id"], unique=False
    )
    op.create_table(
        "database_reviews",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("before_id", sa.String(length=32), nullable=False),
        sa.Column("after_id", sa.String(length=32), nullable=False),
        sa.Column("before_cluster", sa.String(length=255), nullable=False),
        sa.Column("after_cluster", sa.String(length=255), nullable=False),
        sa.Column("node", sa.String(length=200), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["after_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["before_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_database_review_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "before_id",
            "after_id",
            "before_cluster",
            "after_cluster",
            "node",
            "key",
            name="uq_database_review",
        ),
    )
    op.create_index(
        op.f("ix_database_reviews_after_id"), "database_reviews", ["after_id"], unique=False
    )
    op.create_table(
        "feedback_pictures",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("feedback_id", sa.String(length=32), nullable=False),
        sa.Column("comment_id", sa.String(length=32), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(["comment_id"], ["feedback_comments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["feedback_id"], ["feedback.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_feedback_pictures_feedback_id"), "feedback_pictures", ["feedback_id"], unique=False
    )
    op.create_table(
        "hub_decisions",
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("revision", sa.String(length=64), nullable=False),
        sa.Column("reviewer", sa.String(length=32), nullable=False),
        sa.Column("approved", sa.Boolean(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=500), server_default="", nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id", "revision"),
    )
    op.create_table(
        "hub_votes",
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("revision", sa.String(length=64), nullable=False),
        sa.Column("useful", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id", "user_id", "revision"),
    )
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
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cause", sa.Integer(), nullable=True),
        sa.Column("outdated", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kept_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_id"], ["knowledge.id"], name="fk_kept_analysis_case", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_kept_analysis_user"),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_kept_analysis_workspace",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_kept_analyses_case_id"), "kept_analyses", ["case_id"], unique=False)
    op.create_index(
        "ix_kept_analysis_list", "kept_analyses", ["workspace_id", "created_at"], unique=False
    )
    op.create_table(
        "kept_comparisons",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("before_id", sa.String(length=32), nullable=False),
        sa.Column("after_id", sa.String(length=32), nullable=False),
        sa.Column("before_cluster", sa.String(length=255), nullable=False),
        sa.Column("after_cluster", sa.String(length=255), nullable=False),
        sa.Column("joined", sa.Text(), nullable=False),
        sa.Column("apart", sa.Text(), nullable=False),
        sa.Column("updated_by_id", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["after_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["before_id"], ["bus_databases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], name="fk_kept_comparison_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "before_id", "after_id", "before_cluster", "after_cluster", name="uq_kept_comparison"
        ),
    )
    op.create_index(
        op.f("ix_kept_comparisons_after_id"), "kept_comparisons", ["after_id"], unique=False
    )
    op.create_table(
        "knowledge_conflicts",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("a_id", sa.String(length=32), nullable=False),
        sa.Column("b_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("a_says", sa.Text(), nullable=False),
        sa.Column("b_says", sa.Text(), nullable=False),
        sa.Column("texts", sa.String(length=64), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("by_id", sa.String(length=32), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["a_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["b_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "a_id", "b_id", name="uq_conflict"),
    )
    op.create_index(
        op.f("ix_knowledge_conflicts_a_id"), "knowledge_conflicts", ["a_id"], unique=False
    )
    op.create_index(
        op.f("ix_knowledge_conflicts_b_id"), "knowledge_conflicts", ["b_id"], unique=False
    )
    op.create_table(
        "knowledge_facts",
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("trust", sa.String(length=10), nullable=False),
        sa.Column("cause", sa.String(length=200), nullable=True),
        sa.Column("in_text", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["source"], ["knowledge_extractions.source"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("source", "number"),
    )
    op.create_index("ix_fact_node", "knowledge_facts", ["kind", "key"], unique=False)
    op.create_table(
        "knowledge_parts",
        sa.Column("embedding", VECTOR(384).with_variant(sa.LargeBinary(), "sqlite"), nullable=True),
        sa.Column("knowledge_id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("heading", sa.String(length=200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=True),
        sa.Column("fields", sa.JSON(none_as_null=True), nullable=True),
        sa.ForeignKeyConstraint(["knowledge_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("knowledge_id", "number"),
    )
    op.create_index(
        "ix_pending_embeddings",
        "knowledge_parts",
        ["knowledge_id", "number"],
        unique=False,
        sqlite_where=sa.text("embedding IS NULL"),
        postgresql_where=sa.text("embedding IS NULL"),
    )
    op.create_table(
        "knowledge_words",
        sa.Column("word", sa.String(length=60), nullable=False),
        sa.Column("knowledge_id", sa.String(length=32), nullable=False),
        sa.Column("found", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["knowledge_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("word", "knowledge_id"),
    )
    op.create_index(
        op.f("ix_knowledge_words_knowledge_id"), "knowledge_words", ["knowledge_id"], unique=False
    )
    op.create_table(
        "case_fixes",
        sa.Column("case_id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", VECTOR(384).with_variant(sa.LargeBinary(), "sqlite"), nullable=True),
        sa.ForeignKeyConstraint(["case_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("case_id", "number"),
    )
    op.create_table(
        "ticket_groups",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("knowledge_id", sa.String(length=32), nullable=False),
        sa.Column("tickets", sa.JSON(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("worth", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("found", sa.JSON(), nullable=False),
        sa.Column("case_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["case_id"], ["knowledge.id"], name="fk_ticket_group_case", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["knowledge_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_ticket_groups_case_id"), "ticket_groups", ["case_id"], unique=False)
    op.create_index(
        op.f("ix_ticket_groups_knowledge_id"), "ticket_groups", ["knowledge_id"], unique=False
    )
    op.create_table(
        "measurements",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=True),
        sa.Column("folder_id", sa.String(length=32), nullable=True),
        sa.Column("shared", sa.Boolean(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("processed_bytes", sa.BigInteger(), nullable=False),
        sa.Column("chunk_bytes", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        sa.Column("archive_id", sa.String(length=32), nullable=True),
        sa.Column("archive_path", sa.Text(), nullable=True),
        sa.Column("archive_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("video_of", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("progress", sa.Float(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("start_time_ns", sa.BigInteger(), nullable=True),
        sa.Column("duration_ns", sa.BigInteger(), nullable=True),
        sa.Column("frame_count", sa.BigInteger(), nullable=True),
        sa.Column("keep", sa.Boolean(), nullable=False),
        sa.Column("auto_dbc", sa.Boolean(), nullable=False),
        sa.Column("auto_names", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("uploaded_by_id", sa.String(length=32), nullable=False),
        sa.Column("trashed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trashed_by_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["folder_id"], ["folders.id"], name="fk_measurement_folder", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["trashed_by_id"], ["users.id"], name="fk_measurement_trashed_by"),
        sa.ForeignKeyConstraint(
            ["uploaded_by_id"], ["users.id"], name="fk_measurement_uploaded_by"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name="fk_measurement_workspace"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_measurements_archive_fingerprint"),
        "measurements",
        ["archive_fingerprint"],
        unique=False,
    )
    op.create_index(
        op.f("ix_measurements_archive_id"), "measurements", ["archive_id"], unique=False
    )
    op.create_index(
        op.f("ix_measurements_fingerprint"), "measurements", ["fingerprint"], unique=False
    )
    op.create_index(op.f("ix_measurements_folder_id"), "measurements", ["folder_id"], unique=False)
    op.create_index(op.f("ix_measurements_status"), "measurements", ["status"], unique=False)
    op.create_index(op.f("ix_measurements_video_of"), "measurements", ["video_of"], unique=False)
    op.create_index(
        op.f("ix_measurements_workspace_id"), "measurements", ["workspace_id"], unique=False
    )
    op.create_table(
        "analyses",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("signals", sa.JSON(), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("ruled_out", sa.JSON(), nullable=False),
        sa.Column("gap", sa.String(length=8), nullable=True),
        sa.Column("outcome", sa.String(length=10), nullable=True),
        sa.Column("case_id", sa.String(length=32), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cause", sa.Integer(), nullable=True),
        sa.Column("test_id", sa.String(length=32), nullable=True),
        sa.Column("test", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_id"], ["knowledge.id"], name="fk_analysis_case", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["test_id"], ["standard_tests.id"], name="fk_analyses_test", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_analyses_case_id"), "analyses", ["case_id"], unique=False)
    op.create_index(
        op.f("ix_analyses_measurement_id"), "analyses", ["measurement_id"], unique=False
    )
    op.create_index(op.f("ix_analyses_test_id"), "analyses", ["test_id"], unique=False)
    op.create_index(op.f("ix_analyses_user_id"), "analyses", ["user_id"], unique=False)
    op.create_table(
        "bookmarks",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("start_ns", sa.BigInteger(), nullable=False),
        sa.Column("end_ns", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_bookmark_measurement", "bookmarks", ["measurement_id", "start_ns"], unique=False
    )
    op.create_table(
        "changed_recordings",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=32), nullable=False),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.Column("repair", sa.Boolean(), nullable=False),
        sa.Column("counts", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id"),
    )
    op.create_table(
        "check_results",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id"),
    )
    op.create_table(
        "database_attachments",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("database_id", sa.String(length=32), nullable=False),
        sa.Column("can_channel", sa.Integer(), nullable=False),
        sa.Column("j1939", sa.Boolean(), nullable=False),
        sa.Column("cluster", sa.String(length=255), nullable=False),
        sa.Column("matched_messages", sa.Integer(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("same_as", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["database_id"],
            ["bus_databases.id"],
        ),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_database_attachments_measurement_id"),
        "database_attachments",
        ["measurement_id"],
        unique=False,
    )
    op.create_table(
        "frame_id_summary",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("can_channel", sa.Integer(), nullable=False),
        sa.Column("can_id", sa.BigInteger(), nullable=False),
        sa.Column("extended", sa.Boolean(), nullable=False),
        sa.Column("frame_count", sa.BigInteger(), nullable=False),
        sa.Column("first_ns", sa.BigInteger(), nullable=False),
        sa.Column("last_ns", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id", "can_channel", "can_id", "extended"),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_job_state", "jobs", ["state", "created_at"], unique=False)
    op.create_index(op.f("ix_jobs_measurement_id"), "jobs", ["measurement_id"], unique=False)
    op.create_table(
        "names_attachments",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("file_id", sa.String(length=32), nullable=False),
        sa.Column("same_as", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("choices", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["names_files.id"],
        ),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id", "file_id"),
    )
    op.create_table(
        "recording_views",
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "measurement_id"),
    )
    op.create_index(
        op.f("ix_recording_views_measurement_id"),
        "recording_views",
        ["measurement_id"],
        unique=False,
    )
    op.create_table(
        "standard_questions",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("added_by_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["added_by_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_standard_questions_measurement_id"),
        "standard_questions",
        ["measurement_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_standard_questions_workspace_id"),
        "standard_questions",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "upload_chunks",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id", "index"),
    )
    op.create_table(
        "videos",
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=True),
        sa.Column("duration_ns", sa.BigInteger(), nullable=False),
        sa.Column("start_ns", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("measurement_id"),
    )
    op.create_index(op.f("ix_videos_fingerprint"), "videos", ["fingerprint"], unique=False)
    op.create_table(
        "channel_groups",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("source", sa.String(length=255), nullable=False),
        sa.Column("sample_count", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.String(length=8), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("source_index", sa.Integer(), nullable=True),
        sa.Column("attachment_id", sa.String(length=32), nullable=True),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("source_address", sa.Integer(), nullable=True),
        sa.Column("fingerprint", sa.String(length=16), nullable=True),
        sa.ForeignKeyConstraint(["attachment_id"], ["database_attachments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["measurement_id"], ["measurements.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_group_measurement", "channel_groups", ["measurement_id", "kind"], unique=False
    )
    op.create_table(
        "signals",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("group_id", sa.String(length=32), nullable=False),
        sa.Column("source_index", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("unit", sa.String(length=64), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("origin", sa.String(length=512), nullable=False),
        sa.Column("discrete", sa.Boolean(), nullable=False),
        sa.Column("value_table", sa.JSON(), nullable=True),
        sa.Column("file", sa.String(length=255), nullable=True),
        sa.Column("column", sa.String(length=32), nullable=True),
        sa.Column("formula", sa.Text(), nullable=True),
        sa.Column("inputs", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["group_id"], ["channel_groups.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_signals_group_id"), "signals", ["group_id"], unique=False)
    op.create_table(
        "file_times",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("measurement_id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("format", sa.String(length=8), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("upload_seconds", sa.Float(), nullable=True),
        sa.Column("wait_seconds", sa.Float(), nullable=False),
        sa.Column("work_seconds", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_file_times_day"), "file_times", ["day"], unique=False)
    op.create_index(
        op.f("ix_file_times_measurement_id"), "file_times", ["measurement_id"], unique=False
    )
    op.create_table(
        "hub_checks",
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("found", sa.JSON(none_as_null=True), nullable=True),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id"),
    )
    op.create_table(
        "fix_attempts",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.String(length=10), nullable=False),
        sa.Column("where", sa.String(length=300), nullable=False),
        sa.Column("done", sa.String(length=300), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_fix_attempts_entry_id"), "fix_attempts", ["entry_id"])
    op.create_index(op.f("ix_fix_attempts_workspace_id"), "fix_attempts", ["workspace_id"])
    op.create_table(
        "hub_opinions",
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("right", sa.Boolean(), nullable=False),
        sa.Column("why", sa.String(length=500), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id", "user_id"),
    )
    op.create_table(
        "hub_pairs",
        sa.Column("a_id", sa.String(length=32), nullable=False),
        sa.Column("b_id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8)),
        sa.Column("score", sa.Double()),
        sa.Column("same", sa.Boolean()),
        sa.Column("user_id", sa.String(length=32)),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["a_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["b_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("a_id", "b_id"),
    )
    op.create_index("ix_hub_pairs_b_id", "hub_pairs", ["b_id"])
    op.create_table(
        "hub_compared",
        sa.Column("entry_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.String(length=40), nullable=False),
        sa.ForeignKeyConstraint(["entry_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("entry_id"),
    )
    op.create_table(
        "experiences",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("tenant", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("points", sa.JSON(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("by_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_by_id", sa.String(length=32), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_experiences_tenant"), "experiences", ["tenant"])
    op.create_table(
        "experience_cases",
        sa.Column("experience_id", sa.String(length=32), nullable=False),
        sa.Column("case_id", sa.String(length=32), nullable=False),
        sa.Column("seen", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["experience_id"], ["experiences.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["knowledge.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("experience_id", "case_id"),
    )
    op.create_index(op.f("ix_experience_cases_case_id"), "experience_cases", ["case_id"])
    op.create_table(
        "people_days",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("people", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "active_people",
        sa.Column("at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("user_id", sa.String(32), primary_key=True),
    )
    op.create_table(
        "server_problems",
        sa.Column("part", sa.String(length=20), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("told_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("part"),
    )
    op.create_table(
        "server_signs",
        sa.Column("part", sa.String(length=20), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.Text(), server_default="", nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("part"),
    )
    op.create_table(
        "access_keys",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("ending", sa.String(length=8), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("workspace_id", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("told", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_access_key_user", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_access_key_workspace",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_hash", name="uq_access_key_hash"),
    )
    op.create_index("ix_access_keys_user_id", "access_keys", ["user_id"])
    op.create_index("ix_access_keys_workspace_id", "access_keys", ["workspace_id"])


def downgrade() -> None:
    op.drop_table("access_keys")
    op.drop_table("server_signs")
    op.drop_table("server_problems")
    op.drop_table("active_people")
    op.drop_table("people_days")
    op.drop_index(op.f("ix_experience_cases_case_id"), table_name="experience_cases")
    op.drop_table("experience_cases")
    op.drop_index(op.f("ix_experiences_tenant"), table_name="experiences")
    op.drop_table("experiences")
    op.drop_table("hub_compared")
    op.drop_index("ix_hub_pairs_b_id", table_name="hub_pairs")
    op.drop_table("hub_pairs")
    op.drop_table("hub_opinions")
    op.drop_index(op.f("ix_fix_attempts_workspace_id"), table_name="fix_attempts")
    op.drop_index(op.f("ix_fix_attempts_entry_id"), table_name="fix_attempts")
    op.drop_table("fix_attempts")
    op.drop_table("hub_checks")
    op.drop_index(op.f("ix_file_times_measurement_id"), table_name="file_times")
    op.drop_index(op.f("ix_file_times_day"), table_name="file_times")
    op.drop_table("file_times")
    op.drop_index(op.f("ix_signals_group_id"), table_name="signals")
    op.drop_table("signals")
    op.drop_index("ix_group_measurement", table_name="channel_groups")
    op.drop_table("channel_groups")
    op.drop_index(op.f("ix_videos_fingerprint"), table_name="videos")
    op.drop_table("videos")
    op.drop_table("upload_chunks")
    op.drop_index(op.f("ix_standard_questions_workspace_id"), table_name="standard_questions")
    op.drop_index(op.f("ix_standard_questions_measurement_id"), table_name="standard_questions")
    op.drop_table("standard_questions")
    op.drop_index(op.f("ix_recording_views_measurement_id"), table_name="recording_views")
    op.drop_table("recording_views")
    op.drop_table("names_attachments")
    op.drop_index(op.f("ix_jobs_measurement_id"), table_name="jobs")
    op.drop_index("ix_job_state", table_name="jobs")
    op.drop_table("jobs")
    op.drop_table("frame_id_summary")
    op.drop_index(op.f("ix_database_attachments_measurement_id"), table_name="database_attachments")
    op.drop_table("database_attachments")
    op.drop_table("check_results")
    op.drop_table("changed_recordings")
    op.drop_index("ix_bookmark_measurement", table_name="bookmarks")
    op.drop_table("bookmarks")
    op.drop_index(op.f("ix_analyses_user_id"), table_name="analyses")
    op.drop_index(op.f("ix_analyses_test_id"), table_name="analyses")
    op.drop_index(op.f("ix_analyses_measurement_id"), table_name="analyses")
    op.drop_index(op.f("ix_analyses_case_id"), table_name="analyses")
    op.drop_table("analyses")
    op.drop_index(op.f("ix_measurements_workspace_id"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_video_of"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_status"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_folder_id"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_fingerprint"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_archive_id"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_archive_fingerprint"), table_name="measurements")
    op.drop_table("measurements")
    op.drop_index(op.f("ix_ticket_groups_knowledge_id"), table_name="ticket_groups")
    op.drop_index(op.f("ix_ticket_groups_case_id"), table_name="ticket_groups")
    op.drop_table("ticket_groups")
    op.drop_table("case_fixes")
    op.drop_index(op.f("ix_knowledge_words_knowledge_id"), table_name="knowledge_words")
    op.drop_table("knowledge_words")
    op.drop_index(
        "ix_pending_embeddings",
        table_name="knowledge_parts",
        sqlite_where=sa.text("embedding IS NULL"),
        postgresql_where=sa.text("embedding IS NULL"),
    )
    op.drop_table("knowledge_parts")
    op.drop_index("ix_fact_node", table_name="knowledge_facts")
    op.drop_table("knowledge_facts")
    op.drop_index(op.f("ix_knowledge_conflicts_b_id"), table_name="knowledge_conflicts")
    op.drop_index(op.f("ix_knowledge_conflicts_a_id"), table_name="knowledge_conflicts")
    op.drop_table("knowledge_conflicts")
    op.drop_index(op.f("ix_kept_comparisons_after_id"), table_name="kept_comparisons")
    op.drop_table("kept_comparisons")
    op.drop_index("ix_kept_analysis_list", table_name="kept_analyses")
    op.drop_index(op.f("ix_kept_analyses_case_id"), table_name="kept_analyses")
    op.drop_table("kept_analyses")
    op.drop_table("hub_votes")
    op.drop_table("hub_decisions")
    op.drop_index(op.f("ix_feedback_pictures_feedback_id"), table_name="feedback_pictures")
    op.drop_table("feedback_pictures")
    op.drop_index(op.f("ix_database_reviews_after_id"), table_name="database_reviews")
    op.drop_table("database_reviews")
    op.drop_index(op.f("ix_database_comments_after_id"), table_name="database_comments")
    op.drop_index("ix_database_comment_files", table_name="database_comments")
    op.drop_table("database_comments")
    op.drop_index(op.f("ix_database_choices_workspace_id"), table_name="database_choices")
    op.drop_index(op.f("ix_database_choices_recording_id"), table_name="database_choices")
    op.drop_table("database_choices")
    op.drop_index(op.f("ix_case_sightings_measurement_id"), table_name="case_sightings")
    op.drop_table("case_sightings")
    op.drop_index(op.f("ix_workspace_members_user_id"), table_name="workspace_members")
    op.drop_table("workspace_members")
    op.drop_table("status_rules")
    op.drop_index(op.f("ix_standard_tests_workspace_id"), table_name="standard_tests")
    op.drop_table("standard_tests")
    op.drop_table("names_files")
    op.drop_table("learned_signals")
    op.drop_index(op.f("ix_knowledge_extractions_workspace_id"), table_name="knowledge_extractions")
    op.drop_index(op.f("ix_knowledge_extractions_compare"), table_name="knowledge_extractions")
    op.drop_table("knowledge_extractions")
    op.drop_index(op.f("ix_knowledge_workspace_id"), table_name="knowledge")
    op.drop_table("knowledge")
    op.drop_index(op.f("ix_folders_workspace_id"), table_name="folders")
    op.drop_table("folders")
    op.drop_index(op.f("ix_feedback_comments_feedback_id"), table_name="feedback_comments")
    op.drop_table("feedback_comments")
    op.drop_index(op.f("ix_displays_workspace_id"), table_name="displays")
    op.drop_table("displays")
    op.drop_table("code_versions")
    op.drop_index(op.f("ix_code_shares_target_id"), table_name="code_shares")
    op.drop_table("code_shares")
    op.drop_table("code_links")
    op.drop_index(op.f("ix_checks_workspace_id"), table_name="checks")
    op.drop_table("checks")
    op.drop_table("bus_databases")
    op.drop_table("ai_tokens")
    op.drop_index(op.f("ix_access_tokens_user_id"), table_name="access_tokens")
    op.drop_index(op.f("ix_access_tokens_session_hash"), table_name="access_tokens")
    op.drop_table("access_tokens")
    op.drop_index(op.f("ix_access_requests_user_id"), table_name="access_requests")
    op.drop_table("access_requests")
    op.drop_index(op.f("ix_workspaces_team_id"), table_name="workspaces")
    op.drop_index(op.f("ix_workspaces_owner_id"), table_name="workspaces")
    op.drop_table("workspaces")
    op.drop_index(op.f("ix_bill_objections_bill_id"), table_name="bill_objections")
    op.drop_table("bill_objections")
    op.drop_index(op.f("ix_team_services_team_id"), table_name="team_services")
    op.drop_table("team_services")
    op.drop_table("team_days")
    op.drop_table("price_lists")
    op.drop_table("model_prices")
    op.drop_index(op.f("ix_bills_team_id"), table_name="bills")
    op.drop_index(op.f("ix_bills_month"), table_name="bills")
    op.drop_table("bills")
    op.drop_table("billed_months")
    op.drop_index(
        "uq_team_request_waiting",
        table_name="team_requests",
        sqlite_where=sa.text("state = 'waiting'"),
        postgresql_where=sa.text("state = 'waiting'"),
    )
    op.drop_index(op.f("ix_team_requests_user_id"), table_name="team_requests")
    op.drop_index(op.f("ix_team_requests_team_id"), table_name="team_requests")
    op.drop_index(op.f("ix_team_requests_state"), table_name="team_requests")
    op.drop_table("team_requests")
    op.drop_index(op.f("ix_team_proxies_team_id"), table_name="team_proxies")
    op.drop_index(op.f("ix_team_proxies_proxy_id"), table_name="team_proxies")
    op.drop_table("team_proxies")
    op.drop_index(
        "uq_team_member_now",
        table_name="team_members",
        sqlite_where=sa.text("until IS NULL"),
        postgresql_where=sa.text("until IS NULL"),
    )
    op.drop_index(op.f("ix_team_members_user_id"), table_name="team_members")
    op.drop_index(op.f("ix_team_members_team_id"), table_name="team_members")
    op.drop_table("team_members")
    op.drop_index(op.f("ix_team_changes_team_id"), table_name="team_changes")
    op.drop_table("team_changes")
    op.drop_table("teams")
    # ### end Alembic commands ###
    op.drop_table("user_settings")
    op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_index(op.f("ix_saved_searches_owner_id"), table_name="saved_searches")
    op.drop_table("saved_searches")
    op.drop_index(op.f("ix_role_changes_at"), table_name="role_changes")
    op.drop_table("role_changes")
    op.drop_index("ix_notifications_user", table_name="notifications")
    op.drop_index("ix_notifications_mail", table_name="notifications")
    op.drop_index(op.f("ix_notifications_about"), table_name="notifications")
    op.drop_table("notifications")
    op.drop_index(op.f("ix_live_people_user_id"), table_name="live_people")
    op.drop_table("live_people")
    op.drop_index(op.f("ix_feedback_user_id"), table_name="feedback")
    op.drop_index(op.f("ix_feedback_state"), table_name="feedback")
    op.drop_table("feedback")
    op.drop_index(op.f("ix_vehicle_setups_owner"), table_name="vehicle_setups")
    op.drop_table("vehicle_setups")
    op.drop_table("users")
    op.drop_table("usage_days")
    op.drop_index(op.f("ix_signal_links_owner"), table_name="signal_links")
    op.drop_table("signal_links")
    op.drop_table("login_nonces")
    op.drop_table("live_sessions")
    op.drop_table("hub_policies")
    op.drop_table("feedback_numbers")
    op.drop_table("check_names")
    op.drop_index(op.f("ix_ai_usage_days_team_id"), table_name="ai_usage_days")
    op.drop_table("ai_usage_days")
