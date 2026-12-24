"""Command line entry points. Run `uv run localops --help`."""

import typer

from localops.db.session import session_scope

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Passionfruit LocalOps")


@app.callback()
def main() -> None:
    """Listing audits, review replies and post plans for multi-location clients."""


@app.command()
def ingest(
    with_labels: bool = typer.Option(False, help="Also copy the practice labels, for evaluation only"),
):
    """Copy the read-only source data into the application database."""
    from localops.ingest import source
    from localops.ingest.snapshot import save_labels, save_snapshot

    data = source.fetch(source.QUERIES)
    labels = source.fetch(source.LABEL_QUERIES) if with_labels else {}
    with session_scope() as session:
        run = save_snapshot(session, data)
        for dataset, rows in labels.items():
            typer.echo(f"labels/{dataset}: {save_labels(session, dataset, rows)}")
        for table, count in run.rows_read.items():
            typer.echo(f"{table}: {count} read, {run.rows_changed[table]} new or changed")


if __name__ == "__main__":
    app()
