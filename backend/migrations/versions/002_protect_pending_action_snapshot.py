"""Protect pending action snapshots and terminal outcomes.

Revision ID: 002
Revises: 001
"""

from alembic import op

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_pending_action_result() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF ROW(NEW.id, NEW.session_id, NEW.client_request_id, NEW.requested_by,
                   NEW.action_type, NEW.payload, NEW.created_at, NEW.expires_at)
               IS DISTINCT FROM
               ROW(OLD.id, OLD.session_id, OLD.client_request_id, OLD.requested_by,
                   OLD.action_type, OLD.payload, OLD.created_at, OLD.expires_at) THEN
                RAISE EXCEPTION 'Pending action snapshot is immutable' USING ERRCODE = '23514';
            END IF;
            IF OLD.status <> 'PENDING'
                AND ROW(NEW.status, NEW.execution_result, NEW.resolved_at,
                        NEW.confirmed_by, NEW.confirmation_method, NEW.failure_reason)
                    IS DISTINCT FROM
                    ROW(OLD.status, OLD.execution_result, OLD.resolved_at,
                        OLD.confirmed_by, OLD.confirmation_method, OLD.failure_reason) THEN
                RAISE EXCEPTION 'Pending action already resolved' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE OR REPLACE TRIGGER protect_pending_action_result
        BEFORE UPDATE ON pending_actions
        FOR EACH ROW EXECUTE FUNCTION protect_pending_action_result()
    """)


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_pending_action_result() RETURNS trigger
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
        CREATE OR REPLACE TRIGGER protect_pending_action_result
        BEFORE UPDATE OF status, execution_result ON pending_actions
        FOR EACH ROW EXECUTE FUNCTION protect_pending_action_result()
    """)
