"""Command line entry points. Run `uv run localops --help`."""

import logging
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from threading import Thread

import typer
from sqlalchemy import func, select

from localops import logs
from localops.db.session import session_scope

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)

ALL_PARTS = "listings,reviews,content"
NO_KEY = (
    "Reviews and content need Claude, and ANTHROPIC_API_KEY is empty in .env.\n"
    "Add a key, or run the listing audit alone with: --parts listings"
)


@app.callback()
def main(context: typer.Context) -> None:
    """Listing audits, review replies and post plans for multi-location clients."""
    # Someone is reading the results of these two, so hundreds of events would only be in the way.
    watched = context.invoked_subcommand in ("run", "evaluate")
    logs.configure(logging.WARNING if watched else logging.INFO)


def _stop(message: str) -> typer.Exit:
    typer.secho(message, fg=typer.colors.RED, err=True)
    return typer.Exit(1)


def _client_ids(client: str) -> list[str]:
    from localops.db.models import ClientRow

    """'all' means the Passionfruit clients. One that was added by hand has to be named."""
    with session_scope() as session:
        rows = session.execute(select(ClientRow.client_id, ClientRow.is_local).order_by(ClientRow.client_id))
        known = dict(rows.all())
    if not known:
        raise _stop("There is no data yet. Run `localops ingest` first")
    if client == "all":
        return [name for name, is_local in known.items() if not is_local]
    if client not in known:
        raise _stop(f"Unknown client '{client}'. Choose from: all, {', '.join(known)}")
    return [client]


@app.command()
def ingest(
    with_labels: bool = typer.Option(False, help="Also copy the practice labels, for evaluation only"),
):
    """Copy the read-only source data into the application database."""
    from localops.ingest import source
    from localops.ingest.snapshot import save_labels, save_snapshot
    from localops.settings import load_config

    data = source.fetch(source.QUERIES)
    labels = source.fetch(source.LABEL_QUERIES) if with_labels else {}
    with session_scope() as session:
        run = save_snapshot(session, data)
        for dataset, rows in labels.items():
            typer.echo(f"labels/{dataset}: {save_labels(session, dataset, rows)}")
        for table, count in run.rows_read.items():
            typer.echo(f"{table}: {count} read, {run.rows_changed[table]} new or changed")
        for row in run.set_aside:
            typer.secho(f"Set aside, please check the source: {row}", fg=typer.colors.YELLOW)
        known = load_config("brands")
        for client in data["clients"]:
            if client["client_id"] not in known:
                typer.secho(
                    f"{client['client_id']} has no entry in brands.yaml, so the careful defaults apply. For a clinic,"
                    " add one with `healthcare: true` before you run it",
                    fg=typer.colors.YELLOW,
                )


@app.command("add-client")
def add_client(file: Path = typer.Argument(..., exists=True, dir_okay=False, help="A YAML file, kept in private/")):
    """Add or update a client that is not in the Passionfruit data, such as your own business."""
    from localops.ingest.own_client import read_client_file
    from localops.ingest.snapshot import save_snapshot

    try:
        data = read_client_file(file)
        with session_scope() as session:
            run = save_snapshot(session, data, is_local=True)
    except ValueError as problem:
        raise _stop(str(problem)) from None
    for table, count in run.rows_read.items():
        if count:
            typer.echo(f"{table}: {count} read, {run.rows_changed[table]} new or changed")


@app.command()
def run(
    client: str = typer.Option("all", help="A client ID, or 'all'"),
    as_of: datetime = typer.Option(..., formats=["%Y-%m-%d"], help="The date to treat as today"),
    parts: str = typer.Option(ALL_PARTS, help="Comma-separated: listings, reviews, content. Or google alone"),
    budget: float = typer.Option(None, help="Most to spend on AI per client, in USD"),
):
    """Audit listings, triage reviews and plan posts. Everything lands in the approval queue."""
    from localops.db.models import LlmCall
    from localops.domain.enums import Part
    from localops.llm.gateway import AnthropicTransport
    from localops.workflows.runner import RunRefused, ai_is_ready, claim, create_run, execute

    chosen = [part.strip() for part in parts.split(",") if part.strip()]
    if unknown := set(chosen) - set(Part):
        raise _stop(f"Unknown part: {', '.join(sorted(unknown))}. Choose from {ALL_PARTS}, or google alone")
    needs_ai = any(Part(part).needs_ai for part in chosen)
    if needs_ai and not ai_is_ready():
        raise _stop(NO_KEY)
    transport = AnthropicTransport() if needs_ai else None

    total, failed = Decimal(0), False
    for client_id in _client_ids(client):
        try:
            with session_scope() as session:
                limit = Decimal(str(budget)) if budget else None
                mine = claim(create_run(session, client_id, as_of.date(), chosen, budget_usd=limit))
        except RunRefused as refused:
            raise _stop(str(refused)) from None
        run_id = mine.run_id
        typer.echo(f"{client_id}: started run {run_id}")
        status = execute(mine, transport)
        with session_scope() as session:
            calls, cost = session.execute(
                select(func.count(), func.coalesce(func.sum(LlmCall.estimated_cost_usd), 0)).where(
                    LlmCall.run_id == run_id
                )
            ).one()
            _print_run(session, run_id)
        total += cost
        failed |= status != "succeeded"
        typer.echo(f"{client_id}: {status}. {calls} AI calls, estimated ${cost:.4f}")
    typer.echo(f"Estimated AI cost of this run: ${total:.4f}")
    if failed:
        raise typer.Exit(1)


def _print_run(session, run_id) -> None:
    from localops.db.models import WorkflowRun, WorkflowStep

    steps = session.scalars(select(WorkflowStep).filter_by(run_id=run_id).order_by(WorkflowStep.id)).all()
    for step in steps:
        if step.kind in ("google_locations", "audit", "plan_replies", "plan_posts", "finish") and step.result:
            typer.echo(f"  {step.kind.replace('_', ' ')}: {step.result}")
        if step.status == "failed":
            typer.secho(f"  failed: {step.step_key} ({step.error})", fg=typer.colors.RED)
    if error := session.get_one(WorkflowRun, run_id).error:
        typer.secho(f"  {error}", fg=typer.colors.RED)


@app.command("seed-users")
def seed_users():
    """Create the three demo users, or reset their passwords from .env and sign them out everywhere."""
    from localops.api.accounts import set_password
    from localops.db.models import User, UserClient
    from localops.settings import get_settings

    settings = get_settings()
    known = _client_ids("all")
    # The CSM sees two clients and the viewer one, so the access rules can be tried out.
    people = [
        ("admin@localops.example", "Demo Admin", "admin", settings.demo_admin_password, []),
        ("csm@localops.example", "Demo CSM", "csm", settings.demo_csm_password, known[:2]),
        ("viewer@localops.example", "Demo Viewer", "viewer", settings.demo_viewer_password, known[:1]),
    ]
    if not all(password and password.get_secret_value() for *_, password, _ in people):
        raise _stop("Set DEMO_ADMIN_PASSWORD, DEMO_CSM_PASSWORD and DEMO_VIEWER_PASSWORD in .env first")
    with session_scope() as session:
        for email, name, role, password, clients in people:
            user = session.scalars(select(User).filter_by(email=email)).one_or_none()
            if user is None:
                user = User(email=email, name=name, role=role, password_hash="")
                session.add(user)
                session.flush()
            set_password(session, user, password.get_secret_value())
            for client_id in clients:
                session.merge(UserClient(user_id=user.id, client_id=client_id))
            typer.echo(f"{email}: {role}, {', '.join(clients) or 'all clients'}")
    typer.echo("Passwords are the DEMO_* values in .env")


@app.command()
def worker():
    """Run queued work: runs started from the web app, approved texts on their way to Google, and email alerts."""
    from localops import alerts
    from localops.google import publish
    from localops.llm.gateway import AnthropicTransport
    from localops.settings import get_settings
    from localops.workflows.runner import ai_is_ready, work_forever

    if get_settings().google_mode != "off":
        Thread(target=publish.work_forever, name="publisher", daemon=True).start()
    if alerts.recipients():
        Thread(target=alerts.work_forever, name="alerts", daemon=True).start()
    work_forever(AnthropicTransport() if ai_is_ready() else None)


@app.command()
def test_alert():
    """Send one test email to the addresses in ALERT_TO."""
    from localops import alerts

    try:
        to = alerts.send_test()
    except alerts.NotSent as problem:
        raise _stop(str(problem)) from None
    typer.echo(f"Sent to {', '.join(to)}")


@app.command()
def mcp(
    stdio: bool = typer.Option(False, help="Talk to one assistant on this computer. Its token is in LOCALOPS_TOKEN"),
    host: str = typer.Option("127.0.0.1"),
    port: int = typer.Option(8100),
):
    """Let an AI assistant such as Claude work with LocalOps, within the rights of an access token."""
    from localops.settings import get_settings

    for name in ("GOOGLE_CLIENT_SECRET", "GOOGLE_TOKEN_KEY", "RESEND_API_KEY"):
        os.environ[name] = ""  # this program talks to neither Google nor Resend, so it must not be able to
    get_settings.cache_clear()
    from localops.mcp import server

    if not stdio:
        server.run_http(host, port)
        return
    try:
        server.run_stdio(os.environ.pop("LOCALOPS_TOKEN", ""))
    except ValueError as problem:
        raise _stop(str(problem)) from None


@app.command()
def export(
    out: Path = typer.Option(Path("outputs"), help="Folder to write the CSV files to"),
    client: str = typer.Option("all", help="A client ID, or 'all'"),
):
    """Write the CSV deliverables from the latest runs."""
    from localops.exports import save_exports

    ids = _client_ids(client)
    with session_scope() as session:
        written = save_exports(session, ids, out)
    if not written:
        raise _stop("Nothing to export yet. Run `localops run` first")
    for name, count in written.items():
        typer.echo(f"{out / name}: {count} rows")


@app.command()
def evaluate(
    suite: str = typer.Option("all", help="listings, practice, challenge, blind, outputs or all"),
    classify_model: str = typer.Option(None, help="Try another model for the first reading"),
    second_model: str = typer.Option(None, help="Try another model for the second opinion"),
    budget: float = typer.Option(None, help="Most to spend on AI per suite, in USD"),
    fresh: bool = typer.Option(False, help="Ask Claude again instead of reusing earlier answers"),
):
    """Check quality against labels and rules, and record the result."""
    from localops.db.models import ClientRow
    from localops.domain.enums import EvalStage
    from localops.evaluation import challenge, suites
    from localops.llm.gateway import AnthropicTransport, Budget
    from localops.settings import load_config
    from localops.workflows.context import StoredAnswers, record_call, total_left
    from localops.workflows.runner import ai_is_ready

    names = ["listings", "practice", "challenge", "blind", "outputs"] if suite == "all" else [suite]
    tried = {"classify_review": classify_model, "second_opinion": second_model}
    overrides = {task: model for task, model in tried.items() if model}
    limit = Decimal(str(budget or load_config("models")["run_budget_usd"]))
    failed = False
    for name in names:
        try:
            if name in suites.NOTES:
                if name == "practice":
                    with session_scope() as session:
                        examples = suites.practice_examples(session)
                else:
                    examples = challenge.load_examples(challenge.SETS[name])
                if not ai_is_ready():
                    raise suites.NotReady("ANTHROPIC_API_KEY is empty in .env")
                cache = {} if fresh else StoredAnswers()
                with session_scope() as session:
                    clients = dict(session.execute(select(ClientRow.client_id, ClientRow.client_name)).all())
                report = suites.reviews_suite(
                    name,
                    examples,
                    AnthropicTransport(),
                    cache,
                    overrides,
                    names=clients,
                    budget=Budget(limit, total_left),
                    record=record_call,
                )
                unread = report.metrics["model_failures"]
                if name in challenge.SETS and unread and not challenge.has_first_contact(name):
                    # A set is new only once, so a run that was cut short must not use that up.
                    raise suites.NotReady(
                        f"Claude did not read {unread} reviews. The other answers are kept: run it again"
                    )
            elif name in ("listings", "outputs"):
                with session_scope() as session:
                    report = getattr(suites, f"{name}_suite")(session)
            else:
                raise _stop(f"Unknown suite '{name}'")
        except suites.NotReady as reason:
            typer.secho(f"{name}: not run. {reason}", fg=typer.colors.YELLOW)
            failed = True
            continue
        with session_scope() as session:
            for each, folder in challenge.SETS.items():
                challenge.restore_first_contact(session, folder, each)
            saved = suites.save_report(session, report)
            if saved.stage == EvalStage.FIRST_CONTACT:
                path = challenge.write_first_contact(session, saved, challenge.SETS[name])
                typer.echo(f"First contact saved to {path}")
        failed |= not report.passed
        _print_report(report, saved.stage)
    if failed:
        raise typer.Exit(1)


def _print_report(report, stage: str | None) -> None:
    kind = f" ({stage.replace('_', ' ')})" if stage else ""
    typer.secho(f"{report.suite}{kind}: {'passed' if report.passed else 'FAILED'}", bold=True)
    for gate in report.gates:
        mark = "ok  " if gate.passed else "FAIL"
        typer.echo(f"  {mark} {gate.name}: {gate.value} (needs {gate.required})")
    if averages := report.metrics.get("averages"):
        risky = report.metrics["false_safe"]
        typer.echo(f"       average F1: {averages['macro']['f1']} (macro), {averages['weighted']['f1']} (weighted)")
        typer.echo(f"       needed attention but marked safe: {risky['count']} of {risky['of']}")
    for key in ("missed", "false_alarms", "unlabelled_differences", "reply_problems", "post_problems", "repeated"):
        for line in report.metrics.get(key, []):
            typer.echo(f"       {key.replace('_', ' ')}: {line}")
    for result in report.results:
        if not result.correct:
            typer.echo(f"       {result.item_id}: expected {result.expected}, got {result.actual}")
    if report.cost_usd:
        typer.echo(f"  Estimated cost: ${report.cost_usd:.4f}")
    for note in report.notes:
        typer.echo(f"  Note: {note}")


if __name__ == "__main__":
    app()
