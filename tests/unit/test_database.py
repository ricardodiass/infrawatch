import pytest
from sqlalchemy import Engine, text

from app.core.database import build_engine


@pytest.fixture
def engine():
    database_engine = build_engine("sqlite+pysqlite:///:memory:")
    yield database_engine
    database_engine.dispose()


def test_build_engine_returns_sqlalchemy_engine(engine):
    assert isinstance(engine, Engine)


def test_engine_can_execute_sql(engine):
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))

    assert result.scalar_one() == 1


def test_engine_uses_configured_dialect(engine):
    assert engine.dialect.name == "sqlite"
