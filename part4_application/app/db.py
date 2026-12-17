"""Engine and session factory (SQLAlchemy 2.0, psycopg 3 driver)."""
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from .config import DATABASE_URL, SQL_ECHO

# pool_pre_ping survives database restarts; psycopg 3 prepares statements that
# run more than 5 times (prepare_threshold), so hot ORM queries are parsed once.
engine = create_engine(DATABASE_URL, echo=SQL_ECHO, pool_size=5, max_overflow=5, pool_pre_ping=True,
                       connect_args={"prepare_threshold": 5, "options": "-c search_path=edm,health,quote,ml,analytics,ops,public"})
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class QueryCounter:
    """Counts SQL statements sent to the database (used to prove the N+1 fix)."""
    def __init__(self):
        self.count = 0
        self.statements = []

    def __enter__(self):
        event.listen(engine, "before_cursor_execute", self._cb)
        return self

    def __exit__(self, *exc):
        event.remove(engine, "before_cursor_execute", self._cb)

    def _cb(self, conn, cursor, statement, params, context, executemany):
        self.count += 1
        self.statements.append(statement)


@contextmanager
def session_scope():
    """Unit of work: commit on success, roll back everything on error."""
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
