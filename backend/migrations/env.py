from alembic import context

from localops.db.models import Base
from localops.db.session import get_engine


def include_object(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and name == "alembic_version")


engine = context.config.attributes.get("engine") or get_engine()  # a test passes its own
with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()
