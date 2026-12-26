"""The migrations on a database that already holds work from an earlier version."""

import os
import uuid

import psycopg
import pytest
from psycopg.types.json import Json

from tests.conftest import SERVER

pytestmark = pytest.mark.db
NAME = f"localops_migrations_{os.getpid()}"
USER, RUN, ITEM, FIRST, SECOND = (uuid.uuid4() for _ in range(5))

OLD_ROWS = [
    (
        "INSERT INTO users (id, email, name, password_hash, role, active) VALUES (%s, 'c@x', 'C', 'h', 'csm', true)",
        USER,
    ),
    """INSERT INTO clients (client_id, client_name, brand_voice, never_say, escalation_contact, content_hash)
       VALUES ('T1', 'Crumb', 'Warm', '{}', 'ops@x', 'h')""",
    """INSERT INTO locations VALUES ('T1-01', 'T1', 'Crumb', 'Street', '1', '{}', '{}', 'w', 'open', 'h', now())""",
    """INSERT INTO listings (listing_id, name, address, phone, hours, categories, website, photo_count, verified,
       content_hash) VALUES ('L1', 'Crumb', 'Street', '1', '{}', '{}', 'w', 0, true, 'h')""",
    *(
        f"""INSERT INTO reviews (review_id, listing_id, rating, text, author, posted_at, replied, content_hash)
        VALUES ('{key}', 'L1', 1, 't', 'a', now(), false, 'h')"""
        for key in ("r1", "r2", "r3", "r4")
    ),
    (
        """INSERT INTO workflow_runs (id, client_id, as_of, parts, status, budget_usd, cancel_requested)
        VALUES (%s, 'T1', '2026-12-24', '{reviews}', 'succeeded', 1, false)""",
        RUN,
    ),
    *(
        (
            f"""INSERT INTO review_analyses (run_id, review_id, client_id, location_id, decision, primary_theme,
            intents, language, evidence, rule_signals, reason, decided_by, reused)
            VALUES (%s, '{key}', 'T1', 'T1-01', 'needs_human', 'general', '{intents}', 'english', '[]', '[]', 'r',
            'first_reading', false)""",
            RUN,
        )
        for key, intents in (
            ("r1", "{praise,medical_harm}"),
            ("r2", "{praise,billing_dispute}"),
            ("r3", "{praise}"),
            ("r4", "{}"),
        )
    ),
    (
        """INSERT INTO work_items (id, type, subject_key, client_id, location_id, title, lane, priority, status,
        current_version, context) VALUES (%s, 'review_reply', 'r1', 'T1', 'T1-01', 't', 'l', 1, 'PENDING_REVIEW', 2,
        '{}')""",
        ITEM,
    ),
    ("INSERT INTO work_item_versions (work_item_id, version_no, payload, problems) VALUES (%s, 1, '{}', '[]')", ITEM),
    (
        """INSERT INTO work_item_versions (work_item_id, version_no, payload, problems, created_by)
        VALUES (%s, 2, '{}', '[]', %s)""",
        ITEM,
        USER,
    ),
    *(
        (
            f"""INSERT INTO eval.eval_runs (id, created_at, suite, dataset_version, models, prompt_versions, metrics,
            gates, passed, cost_usd) VALUES (%s, '{day}', '{suite}', 'v', '{{}}', '{{}}', '{{}}', '[]', true, 0)""",
            run,
        )
        for run, suite, day in (
            (SECOND, "challenge", "2026-12-02"),
            (FIRST, "challenge", "2026-12-01"),
            (uuid.uuid4(), "practice", "2026-11-30"),
            (uuid.uuid4(), "listings", "2026-11-30"),
        )
    ),
    (
        """INSERT INTO eval.eval_results (eval_run_id, item_id, expected, actual, correct, weight, detail)
        VALUES (%s, 'C-1', 'needs_human', 'needs_human', true, 1, %s)""",
        FIRST,
        Json({}),
    ),
]


CALLS = {  # id: task, subject, client, and the workflow it belongs to
    uuid.uuid4(): ("classify_review", "r1", "T1", "reviews"),
    uuid.uuid4(): ("second_opinion", "r1", "T1", "reviews"),
    uuid.uuid4(): ("draft_reply", "r1", "T1", "replies"),
    uuid.uuid4(): ("check_meaning", "r1", "T1", "replies"),
    uuid.uuid4(): ("check_meaning", "of-1", "T1", "posts"),
    uuid.uuid4(): ("write_posts", "of-1", "T1", "posts"),
    uuid.uuid4(): ("extract_offer", "of-1", "T1", "posts"),
    uuid.uuid4(): ("draft_reply", "C-1", None, "evaluation"),
}
OLD_ROWS += [
    """INSERT INTO offers (offer_id, client_id, location_ids, title, details, start_date, end_date, content_hash)
       VALUES ('of-1', 'T1', '{T1-01}', 't', 'd', '2026-12-28', '2026-12-29', 'h')""",
    *(
        (
            """INSERT INTO llm_calls (id, task, subject_id, client_id, provider, model, prompt_version, input_tokens,
            output_tokens, cache_read_tokens, cache_write_tokens, estimated_cost_usd, latency_ms, attempt, success)
            VALUES (%s, %s, %s, %s, 'p', 'm', 'v', 1, 1, 0, 0, 0.01, 1, 1, true)""",
            call,
            task,
            subject,
            client,
        )
        for call, (task, subject, client, _) in CALLS.items()
    ),
]


# Two active runs of one client, which nothing in the database prevented before.
WAITING, WORKING = uuid.uuid4(), uuid.uuid4()
OLD_ROWS += [
    *(
        (
            f"""INSERT INTO workflow_runs (id, client_id, as_of, parts, status, budget_usd, cancel_requested)
            VALUES (%s, 'T1', '2026-12-24', '{{reviews}}', '{status}', 1, false)""",
            run,
        )
        for run, status in ((WAITING, "queued"), (WORKING, "running"))
    ),
    *(
        (
            """INSERT INTO workflow_steps (run_id, step_key, kind, subject, result, stage, status, attempts)
            VALUES (%s, 'classify', 'classify', '{}', '{}', 1, 'pending', 0)""",
            run,
        )
        for run in (WAITING, WORKING)
    ),
]


@pytest.fixture(scope="module")
def config():
    from alembic.config import Config

    from localops.settings import ROOT

    return Config(str(ROOT / "alembic.ini"))


@pytest.fixture(scope="module")
def upgraded(config):
    """A database at version 0002 with old rows, brought up to date."""
    from alembic import command
    from sqlalchemy import create_engine

    address = f"postgresql://localops:localops@{SERVER}"
    try:
        admin = psycopg.connect(f"{address}/postgres", autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("The local database is not running. Start it with: docker compose up -d db")
    with admin:
        admin.execute(f"CREATE DATABASE {NAME}")
        try:
            engine = create_engine(f"postgresql+psycopg://localops:localops@{SERVER}/{NAME}")
            config.attributes["engine"] = engine
            command.upgrade(config, "0002")
            with psycopg.connect(f"{address}/{NAME}") as old:
                for row in OLD_ROWS:
                    statement, *values = row if isinstance(row, tuple) else (row,)
                    old.execute(statement, values or None)
            command.upgrade(config, "head")
            with psycopg.connect(f"{address}/{NAME}", autocommit=True) as connection:
                yield connection
            engine.dispose()
        finally:
            admin.execute(f"DROP DATABASE {NAME} WITH (FORCE)")


def test_old_reviews_get_the_risk_that_follows_from_their_intents(upgraded):
    rows = upgraded.execute("SELECT review_id, risk_level FROM review_analyses ORDER BY review_id").fetchall()
    assert rows == [("r1", "high"), ("r2", "medium"), ("r3", "low"), ("r4", "medium")]


def test_the_earliest_challenge_run_becomes_the_first_contact(upgraded):
    stages = dict(upgraded.execute("SELECT id, stage FROM eval.eval_runs WHERE suite = 'challenge'").fetchall())
    assert stages == {FIRST: "first_contact", SECOND: "regression"}
    others = dict(upgraded.execute("SELECT suite, stage FROM eval.eval_runs WHERE suite <> 'challenge'").fetchall())
    assert others == {"practice": "regression", "listings": None}


def test_old_label_versions_are_worked_out_like_new_ones(upgraded):
    from localops.evaluation.suites import version_of

    (found,) = upgraded.execute("SELECT label_version FROM eval.eval_runs WHERE id = %s", [FIRST]).fetchone()
    assert found == version_of([("C-1", "needs_human")])


def test_old_edits_are_marked_as_never_checked(upgraded):
    rows = upgraded.execute("SELECT version_no, problems FROM work_item_versions ORDER BY version_no").fetchall()
    assert [[problem["code"] for problem in problems] for _, problems in rows] == [[], ["not_checked"]]


def test_old_texts_get_the_state_that_follows_from_their_problems(upgraded):
    rows = upgraded.execute(
        "SELECT version_no, validation, checked_with FROM work_item_versions ORDER BY version_no"
    ).fetchall()
    assert rows == [(1, "passed", None), (2, "not_checked", None)]


def test_an_unfinished_check_is_a_problem_again_after_going_back(upgraded, config):
    from alembic import command

    upgraded.execute(
        "INSERT INTO work_item_versions (work_item_id, version_no, payload, problems) VALUES (%s, 3, '{}', '[]')",
        [ITEM],
    )
    command.downgrade(config, "0007")
    ((problems,),) = upgraded.execute("SELECT problems FROM work_item_versions WHERE version_no = 3").fetchall()
    assert [problem["code"] for problem in problems] == ["not_checked"]
    command.upgrade(config, "head")
    ((state,),) = upgraded.execute("SELECT validation FROM work_item_versions WHERE version_no = 3").fetchall()
    assert state == "not_checked"


def test_old_calls_get_a_workflow_but_nothing_we_never_recorded(upgraded):
    rows = upgraded.execute("SELECT id, workflow, is_rewrite, sdk_retries FROM llm_calls").fetchall()
    assert {call: workflow for call, workflow, *_ in rows} == {call: row[-1] for call, row in CALLS.items()}
    assert {(rewrite, retries) for _, _, rewrite, retries in rows} == {(None, None)}


def test_a_second_active_run_is_closed_with_a_reason(upgraded):
    runs = upgraded.execute(
        """SELECT run.id, run.status, run.error IS NOT NULL, step.status FROM workflow_runs AS run
        JOIN workflow_steps AS step ON step.run_id = run.id"""
    ).fetchall()
    assert {row[0]: row[1:] for row in runs} == {
        WORKING: ("running", False, "pending"),
        WAITING: ("cancelled", True, "cancelled"),
    }


def test_old_questions_are_traced_to_the_part_that_asked(upgraded, config):
    from alembic import command

    command.downgrade(config, "0014")
    ((run, client),) = upgraded.execute("SELECT id, client_id FROM workflow_runs LIMIT 1").fetchall()
    for topic in ("Google profile not linked", "offer wording"):
        upgraded.execute(
            "INSERT INTO advisories (run_id, client_id, topic, observation, question) VALUES (%s, %s, %s, '', '')",
            [run, client, topic],
        )
    command.upgrade(config, "head")
    found = dict(upgraded.execute("SELECT topic, part FROM advisories").fetchall())
    assert found == {"Google profile not linked": "listings", "offer wording": "content"}


def test_an_unusual_status_counts_as_closed_after_going_back(upgraded, config):
    from alembic import command

    ((place,),) = upgraded.execute("SELECT location_id FROM locations LIMIT 1").fetchall()
    upgraded.execute("UPDATE locations SET status = 'temporarily_closed' WHERE location_id = %s", [place])
    command.downgrade(config, "0014")
    ((status,),) = upgraded.execute("SELECT status FROM locations WHERE location_id = %s", [place]).fetchall()
    assert status == "closed"
    command.upgrade(config, "head")
