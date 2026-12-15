import pytest
from sqlalchemy import text


@pytest.fixture(scope="session")
def db():
    """Skip DB-backed tests when the local Postgres is not available."""
    from ace.db.session import get_engine
    try:
        eng = get_engine()
        with eng.connect() as c:
            n = c.execute(text("SELECT count(*) FROM matches")).scalar()
    except Exception as e:  # pragma: no cover
        pytest.skip(f"database unavailable: {e}")
    if not n:
        pytest.skip("database empty: run `ace ingest` first")
    return eng
