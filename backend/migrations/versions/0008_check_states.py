"""Every text says whether it was checked, and by what

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"

TABLE = "work_item_versions"
STATES = "validation IN ('pending', 'passed', 'failed', 'not_checked')"
INTERRUPTED = '[{"code": "not_checked", "message": "The AI check of this text was interrupted"}]'


def upgrade() -> None:
    # 'pending' is the default, so a text that nobody checked can never look like one that passed.
    op.add_column(TABLE, sa.Column("validation", sa.Text, nullable=False, server_default="pending"))
    op.add_column(TABLE, sa.Column("checked_with", JSONB))
    op.execute(f"DROP TRIGGER keep_history ON {TABLE}")
    # The rules behind old results were not recorded, so `checked_with` stays empty for them.
    op.execute(f"""
        UPDATE {TABLE} SET validation = CASE
            WHEN problems = '[]' THEN 'passed'
            WHEN jsonb_path_exists(problems, '$[*] ? (@.code != "not_checked")') THEN 'failed'
            ELSE 'not_checked'
        END
    """)
    op.create_check_constraint(op.f(f"ck_{TABLE}_validation_valid"), TABLE, STATES)
    op.create_check_constraint(
        op.f(f"ck_{TABLE}_passed_without_problems"), TABLE, "validation <> 'passed' OR problems = '[]'"
    )
    # The words stay as they are for ever. Only the result of a check may be added, and only once.
    op.execute("""
        CREATE FUNCTION allow_one_result() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            result text[] := ARRAY['validation', 'problems', 'checked_with'];
        BEGIN
            IF TG_OP = 'UPDATE' AND OLD.validation = 'pending' AND NEW.validation <> 'pending'
                AND to_jsonb(NEW) - result = to_jsonb(OLD) - result THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'Rows in % are history and cannot be changed', TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation';
        END $$
    """)
    op.execute(f"""
        CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON {TABLE}
        FOR EACH ROW EXECUTE FUNCTION allow_one_result()
    """)


def downgrade() -> None:
    op.execute(f"DROP TRIGGER keep_history ON {TABLE}")
    op.execute("DROP FUNCTION allow_one_result")
    # The older version reads "no problems" as passed, so an unfinished check must become a problem.
    op.execute(
        sa.text(f"UPDATE {TABLE} SET problems = CAST(:problem AS jsonb) WHERE validation = 'pending'").bindparams(
            problem=INTERRUPTED
        )
    )
    for rule in ("passed_without_problems", "validation_valid"):
        op.drop_constraint(op.f(f"ck_{TABLE}_{rule}"), TABLE)
    op.drop_column(TABLE, "checked_with")
    op.drop_column(TABLE, "validation")
    op.execute(f"""
        CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON {TABLE}
        FOR EACH ROW EXECUTE FUNCTION refuse_to_change_history()
    """)
