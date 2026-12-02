import pytest

from app.config import Settings


@pytest.mark.parametrize("raw", ["postgresql://u:p@h/db?sslmode=require", "postgres://u:p@h/db?sslmode=require",
                                 ' "postgresql://u:p@h/db?sslmode=require" ', "postgresql+psycopg://u:p@h/db?sslmode=require"])
def test_postgres_urls_are_normalised_to_psycopg3(raw: str) -> None:
    assert Settings(database_url=raw).database_url == "postgresql+psycopg://u:p@h/db?sslmode=require"


def test_sqlite_url_is_untouched() -> None:
    assert Settings(database_url="sqlite:///data/dev.db").database_url == "sqlite:///data/dev.db"
