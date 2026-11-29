from alembic import context

from app.config import Settings
from app.db import database_engine


def run_migrations():
    path = Settings().database_path
    engine = database_engine(path)
    if context.is_offline_mode():
        context.configure(url=engine.url, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
