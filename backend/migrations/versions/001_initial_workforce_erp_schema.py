"""Initial workforce ERP schema

Revision ID: 001
Revises:
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public")
    op.execute("CREATE SEQUENCE employee_code_seq")
    op.execute("CREATE SEQUENCE project_code_seq")
    op.execute("CREATE SEQUENCE task_code_seq")
    op.create_table(
        "departments",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_departments")),
    )
    op.create_index(
        "uq_departments_name",
        "departments",
        [sa.literal_column("lower(btrim(name))")],
        unique=True,
    )
    op.create_table(
        "skills",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skills")),
    )
    op.create_index(
        "uq_skills_name",
        "skills",
        [sa.literal_column("lower(btrim(name))")],
        unique=True,
    )
    op.create_table(
        "users",
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('ADMIN', 'TEAM_LEAD', 'EMPLOYEE')", name=op.f("ck_users_role")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_index(
        "uq_users_email",
        "users",
        [sa.literal_column("lower(btrim(email))")],
        unique=True,
    )
    op.create_table(
        "auth_sessions",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("refresh_token_hash", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_auth_sessions_expiry_after_creation"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_auth_sessions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
    )
    op.create_index(
        "ix_auth_sessions_user_expiry",
        "auth_sessions",
        ["user_id", "expires_at"],
        unique=False,
    )
    op.create_table(
        "axi_sessions",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=150), nullable=True),
        sa.Column(
            "context",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("preferred_language", sa.String(length=10), nullable=True),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_axi_sessions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_axi_sessions")),
    )
    op.create_index(
        "ix_axi_sessions_user_activity",
        "axi_sessions",
        ["user_id", "last_activity_at"],
        unique=False,
    )
    op.create_table(
        "employees",
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("employee_code", sa.String(length=20), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("department_id", sa.UUID(), nullable=False),
        sa.Column("designation", sa.String(length=100), nullable=False),
        sa.Column(
            "weekly_capacity_hours", sa.Numeric(precision=5, scale=2), nullable=False
        ),
        sa.Column(
            "weekly_buffer_hours",
            sa.Numeric(precision=5, scale=2),
            server_default="0",
            nullable=False,
        ),
        sa.Column("joining_date", sa.Date(), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "weekly_buffer_hours BETWEEN 0 AND weekly_capacity_hours",
            name=op.f("ck_employees_buffer_range"),
        ),
        sa.CheckConstraint(
            "weekly_capacity_hours > 0 AND weekly_capacity_hours <= 168",
            name=op.f("ck_employees_capacity_range"),
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["departments.id"],
            name=op.f("fk_employees_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_employees_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employees")),
        sa.UniqueConstraint("employee_code", name=op.f("uq_employees_employee_code")),
        sa.UniqueConstraint("user_id", name=op.f("uq_employees_user_id")),
    )
    op.create_index(
        "ix_employees_department_active",
        "employees",
        ["department_id", "is_active"],
        unique=False,
    )
    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_system_settings_updated_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_system_settings")),
    )
    op.create_table(
        "axi_messages",
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("input_mode", sa.String(length=10), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "input_mode IN ('TEXT', 'VOICE')", name=op.f("ck_axi_messages_input_mode")
        ),
        sa.CheckConstraint(
            "role IN ('USER', 'ASSISTANT')", name=op.f("ck_axi_messages_role")
        ),
        sa.CheckConstraint(
            "sequence_number > 0", name=op.f("ck_axi_messages_positive_sequence")
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["axi_sessions.id"],
            name=op.f("fk_axi_messages_session_id_axi_sessions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_axi_messages")),
        sa.UniqueConstraint(
            "session_id", "sequence_number", name=op.f("uq_axi_messages_session_id")
        ),
    )
    op.create_table(
        "employee_skills",
        sa.Column("employee_id", sa.UUID(), nullable=False),
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name=op.f("fk_employee_skills_employee_id_employees"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_employee_skills_skill_id_skills"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "employee_id", "skill_id", name=op.f("pk_employee_skills")
        ),
    )
    op.create_index(
        "ix_employee_skills_skill_employee",
        "employee_skills",
        ["skill_id", "employee_id"],
        unique=False,
    )
    op.create_table(
        "leave_requests",
        sa.Column("employee_id", sa.UUID(), nullable=False),
        sa.Column("leave_type", sa.String(length=20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("day_fraction", sa.Numeric(precision=2, scale=1), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        postgresql.ExcludeConstraint(
            (sa.column("employee_id"), "="),
            (sa.text("daterange(start_date, end_date, '[]')"), "&&"),
            where=sa.text("status IN ('PENDING', 'APPROVED')"),
            using="gist",
            name="ex_leave_requests_active_overlap",
        ),
        sa.CheckConstraint(
            "leave_type IN ('CASUAL', 'SICK', 'OTHER')",
            name=op.f("ck_leave_requests_leave_type"),
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name=op.f("ck_leave_requests_status"),
        ),
        sa.CheckConstraint(
            "day_fraction = 1.0 OR (day_fraction = 0.5 AND end_date = start_date)",
            name=op.f("ck_leave_requests_day_fraction"),
        ),
        sa.CheckConstraint(
            "end_date >= start_date", name=op.f("ck_leave_requests_date_range")
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name=op.f("fk_leave_requests_employee_id_employees"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_leave_requests_reviewed_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_requests")),
    )
    op.create_index(
        "ix_leave_requests_employee_status_start",
        "leave_requests",
        ["employee_id", "status", "start_date"],
        unique=False,
    )
    op.create_table(
        "pending_actions",
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("client_request_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.UUID(), nullable=False),
        sa.Column("action_type", sa.String(length=50), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("confirmed_by", sa.UUID(), nullable=True),
        sa.Column("confirmation_method", sa.String(length=10), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column(
            "execution_result",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("voice_challenge_hash", sa.Text(), nullable=True),
        sa.Column(
            "voice_challenge_expires_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("voice_challenge_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("voice_challenge_auth_session_id", sa.UUID(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'PENDING') = (resolved_at IS NULL)",
            name=op.f("ck_pending_actions_resolution"),
        ),
        sa.CheckConstraint(
            "action_type IN ('ASSIGN_TASK', 'ADD_MEMBER_AND_ASSIGN_TASK')",
            name=op.f("ck_pending_actions_action_type"),
        ),
        sa.CheckConstraint(
            "confirmation_method IN ('UI', 'VOICE')",
            name=op.f("ck_pending_actions_confirmation_method"),
        ),
        sa.CheckConstraint(
            "status <> 'EXECUTED' OR (confirmed_by IS NOT NULL AND confirmation_method IS NOT NULL AND execution_result IS NOT NULL)",
            name=op.f("ck_pending_actions_execution"),
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'EXECUTED', 'REJECTED', 'FAILED', 'EXPIRED')",
            name=op.f("ck_pending_actions_status"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_pending_actions_expiry_after_creation"),
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_by"],
            ["users.id"],
            name=op.f("fk_pending_actions_confirmed_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name=op.f("fk_pending_actions_requested_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["axi_sessions.id"],
            name=op.f("fk_pending_actions_session_id_axi_sessions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["voice_challenge_auth_session_id"],
            ["auth_sessions.id"],
            name=op.f(
                "fk_pending_actions_voice_challenge_auth_session_id_auth_sessions"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pending_actions")),
        sa.UniqueConstraint(
            "session_id",
            "client_request_id",
            name=op.f("uq_pending_actions_session_id"),
        ),
    )
    op.create_index(
        "ix_pending_actions_requester_status_expiry",
        "pending_actions",
        ["requested_by", "status", "expires_at"],
        unique=False,
    )
    op.create_index(
        "uq_pending_actions_pending_session",
        "pending_actions",
        ["session_id"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )
    op.create_table(
        "projects",
        sa.Column("project_code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("lead_employee_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('PLANNED', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'CANCELLED')",
            name=op.f("ck_projects_status"),
        ),
        sa.CheckConstraint(
            "due_date >= start_date", name=op.f("ck_projects_date_range")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_projects_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["lead_employee_id"],
            ["employees.id"],
            name=op.f("fk_projects_lead_employee_id_employees"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
        sa.UniqueConstraint("project_code", name=op.f("uq_projects_project_code")),
    )
    op.create_index(
        "ix_projects_lead_status",
        "projects",
        ["lead_employee_id", "status"],
        unique=False,
    )
    op.create_table(
        "audit_logs",
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("entity_key", sa.String(length=100), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column(
            "old_values",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "new_values",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("pending_action_id", sa.UUID(), nullable=True),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('MANUAL', 'AXI', 'SYSTEM')", name=op.f("ck_audit_logs_source")
        ),
        sa.CheckConstraint(
            "(entity_id IS NULL) <> (entity_key IS NULL)",
            name=op.f("ck_audit_logs_one_entity_locator"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_audit_logs_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["pending_action_id"],
            ["pending_actions.id"],
            name=op.f("fk_audit_logs_pending_action_id_pending_actions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(
        "ix_audit_logs_actor_created",
        "audit_logs",
        ["actor_user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_entity_id_created",
        "audit_logs",
        ["entity_type", "entity_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_entity_key_created",
        "audit_logs",
        ["entity_type", "entity_key", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_pending_action_id",
        "audit_logs",
        ["pending_action_id"],
        unique=False,
    )
    op.create_index(
        "ix_audit_logs_request_id", "audit_logs", ["request_id"], unique=False
    )
    op.create_table(
        "project_members",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("employee_id", sa.UUID(), nullable=False),
        sa.Column("added_by", sa.UUID(), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["added_by"],
            ["users.id"],
            name=op.f("fk_project_members_added_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name=op.f("fk_project_members_employee_id_employees"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_project_members_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "project_id", "employee_id", name=op.f("pk_project_members")
        ),
    )
    op.create_index(
        "ix_project_members_employee_project",
        "project_members",
        ["employee_id", "project_id"],
        unique=False,
    )
    op.create_table(
        "tasks",
        sa.Column("task_code", sa.String(length=20), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("assigned_employee_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.String(length=10), nullable=False),
        sa.Column("estimated_hours", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'DONE') = (completed_at IS NOT NULL)",
            name=op.f("ck_tasks_completion"),
        ),
        sa.CheckConstraint(
            "priority IN ('LOW', 'MEDIUM', 'HIGH', 'URGENT')",
            name=op.f("ck_tasks_priority"),
        ),
        sa.CheckConstraint(
            "status IN ('TO_DO', 'IN_PROGRESS', 'IN_REVIEW', 'DONE', 'CANCELLED')",
            name=op.f("ck_tasks_status"),
        ),
        sa.CheckConstraint(
            "estimated_hours > 0", name=op.f("ck_tasks_positive_estimate")
        ),
        sa.ForeignKeyConstraint(
            ["assigned_employee_id"],
            ["employees.id"],
            name=op.f("fk_tasks_assigned_employee_id_employees"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_tasks_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_tasks_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
        sa.UniqueConstraint("task_code", name=op.f("uq_tasks_task_code")),
    )
    op.create_index(
        "ix_tasks_employee_due",
        "tasks",
        ["assigned_employee_id", "due_date"],
        unique=False,
    )
    op.create_index(
        "ix_tasks_project_status", "tasks", ["project_id", "status"], unique=False
    )
    op.create_table(
        "task_assignment_history",
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("employee_id", sa.UUID(), nullable=False),
        sa.Column("assigned_by", sa.UUID(), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("unassigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "unassigned_at >= assigned_at",
            name=op.f("ck_task_assignment_history_assignment_range"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"],
            ["users.id"],
            name=op.f("fk_task_assignment_history_assigned_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name=op.f("fk_task_assignment_history_employee_id_employees"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_task_assignment_history_task_id_tasks"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_task_assignment_history")),
    )
    op.create_index(
        "ix_task_assignment_history_employee_task",
        "task_assignment_history",
        ["employee_id", "task_id"],
        unique=False,
    )
    op.create_index(
        "ix_task_assignment_history_task_assigned",
        "task_assignment_history",
        ["task_id", "assigned_at"],
        unique=False,
    )
    op.create_index(
        "uq_task_assignment_history_open",
        "task_assignment_history",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text("unassigned_at IS NULL"),
    )
    op.create_table(
        "task_required_skills",
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_task_required_skills_skill_id_skills"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_task_required_skills_task_id_tasks"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "task_id", "skill_id", name=op.f("pk_task_required_skills")
        ),
    )
    op.create_index(
        "ix_task_required_skills_skill_task",
        "task_required_skills",
        ["skill_id", "task_id"],
        unique=False,
    )
    op.create_table(
        "time_logs",
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("employee_id", sa.UUID(), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("hours", sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "hours > 0 AND hours <= 24", name=op.f("ck_time_logs_hours_range")
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name=op.f("fk_time_logs_employee_id_employees"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["tasks.id"],
            name=op.f("fk_time_logs_task_id_tasks"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_time_logs")),
    )
    op.create_index(
        "ix_time_logs_employee_work_date",
        "time_logs",
        ["employee_id", "work_date"],
        unique=False,
    )
    op.create_index("ix_time_logs_task_id", "time_logs", ["task_id"], unique=False)
    op.execute("""
        CREATE FUNCTION protect_pending_action_result() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status <> 'PENDING'
                AND (NEW.status IS DISTINCT FROM OLD.status
                    OR NEW.execution_result IS DISTINCT FROM OLD.execution_result) THEN
                RAISE EXCEPTION 'Pending action already resolved' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER protect_pending_action_result
        BEFORE UPDATE OF status, execution_result ON pending_actions
        FOR EACH ROW EXECUTE FUNCTION protect_pending_action_result()
    """)
    op.execute("""
        GRANT SELECT, INSERT, UPDATE ON auth_sessions, axi_sessions, departments,
            employees, leave_requests, pending_actions, project_members, projects,
            skills, system_settings, task_assignment_history, tasks, time_logs, users
            TO erp_runtime
    """)
    op.execute("""
        GRANT SELECT, INSERT, DELETE ON axi_messages, employee_skills, task_required_skills
            TO erp_runtime
    """)
    op.execute("GRANT UPDATE ON axi_messages TO erp_runtime")
    op.execute("GRANT DELETE ON auth_sessions TO erp_runtime")
    op.execute("GRANT SELECT, INSERT ON audit_logs TO erp_runtime")
    op.execute("""
        GRANT USAGE ON SEQUENCE employee_code_seq, project_code_seq, task_code_seq TO erp_runtime
    """)


def downgrade() -> None:
    op.drop_index("ix_time_logs_task_id", table_name="time_logs")
    op.drop_index("ix_time_logs_employee_work_date", table_name="time_logs")
    op.drop_table("time_logs")
    op.drop_index(
        "ix_task_required_skills_skill_task", table_name="task_required_skills"
    )
    op.drop_table("task_required_skills")
    op.drop_index(
        "uq_task_assignment_history_open",
        table_name="task_assignment_history",
        postgresql_where=sa.text("unassigned_at IS NULL"),
    )
    op.drop_index(
        "ix_task_assignment_history_task_assigned", table_name="task_assignment_history"
    )
    op.drop_index(
        "ix_task_assignment_history_employee_task", table_name="task_assignment_history"
    )
    op.drop_table("task_assignment_history")
    op.drop_index("ix_tasks_project_status", table_name="tasks")
    op.drop_index("ix_tasks_employee_due", table_name="tasks")
    op.drop_table("tasks")
    op.drop_index("ix_project_members_employee_project", table_name="project_members")
    op.drop_table("project_members")
    op.drop_index("ix_audit_logs_request_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_pending_action_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_entity_key_created", table_name="audit_logs")
    op.drop_index("ix_audit_logs_entity_id_created", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_created", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_projects_lead_status", table_name="projects")
    op.drop_table("projects")
    op.drop_index(
        "uq_pending_actions_pending_session",
        table_name="pending_actions",
        postgresql_where=sa.text("status = 'PENDING'"),
    )
    op.drop_index(
        "ix_pending_actions_requester_status_expiry", table_name="pending_actions"
    )
    op.drop_table("pending_actions")
    op.drop_index(
        "ix_leave_requests_employee_status_start", table_name="leave_requests"
    )
    op.drop_table("leave_requests")
    op.drop_index("ix_employee_skills_skill_employee", table_name="employee_skills")
    op.drop_table("employee_skills")
    op.drop_table("axi_messages")
    op.drop_table("system_settings")
    op.drop_index("ix_employees_department_active", table_name="employees")
    op.drop_table("employees")
    op.drop_index("ix_axi_sessions_user_activity", table_name="axi_sessions")
    op.drop_table("axi_sessions")
    op.drop_index("ix_auth_sessions_user_expiry", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("uq_users_email", table_name="users")
    op.drop_table("users")
    op.drop_index("uq_skills_name", table_name="skills")
    op.drop_table("skills")
    op.drop_index("uq_departments_name", table_name="departments")
    op.drop_table("departments")
    op.execute("DROP FUNCTION protect_pending_action_result()")
    op.execute("DROP SEQUENCE task_code_seq")
    op.execute("DROP SEQUENCE project_code_seq")
    op.execute("DROP SEQUENCE employee_code_seq")
    # Keep the extension in case it was already installed or used by another schema.
