"""MySQL and SQL Server connection strings use the drivers that are installed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

from core.services.connection import (
    ConnectionError,
    ConnectionService,
    _is_user_schema,
    read_only_engine,
    with_installed_driver,
)

LOGIN = "analyst:" + "pw"


@pytest.mark.parametrize(
    ("typed", "used"),
    [
        (f"mysql://{LOGIN}@db/shop", f"mysql+pymysql://{LOGIN}@db/shop"),
        (f"MySQL://{LOGIN}@db/shop", f"mysql+pymysql://{LOGIN}@db/shop"),
        (f"mariadb://{LOGIN}@db/shop", f"mariadb+pymysql://{LOGIN}@db/shop"),
        (f"mssql://{LOGIN}@db:1433/shop", f"mssql+pymssql://{LOGIN}@db:1433/shop"),
    ],
)
def test_a_dsn_without_a_driver_gets_the_installed_one(typed, used):
    assert with_installed_driver(typed) == used


@pytest.mark.parametrize(
    "dsn",
    [
        f"mssql+pyodbc://{LOGIN}@db/shop",
        f"mysql+mysqldb://{LOGIN}@db/shop",
        f"postgresql://{LOGIN}@db/shop",
        "sqlite:///shop.db",
        "not a dsn",
    ],
)
def test_other_dsns_are_left_as_typed(dsn):
    assert with_installed_driver(dsn) == dsn


@pytest.mark.parametrize(
    ("dsn", "driver"),
    [(f"mysql://{LOGIN}@db/shop", "pymysql"), (f"mssql://{LOGIN}@db/shop", "pymssql")],
)
def test_the_installed_drivers_load(dsn, driver):
    """Building an engine imports the driver; it does not connect."""
    assert create_engine(with_installed_driver(dsn)).driver == driver
    assert read_only_engine(dsn).driver == driver


def test_the_snowflake_driver_loads_and_reads_database_and_schema():
    engine = read_only_engine(f"snowflake://{LOGIN}@account/SALES/PUBLIC?warehouse=WH")

    assert engine.dialect.name == "snowflake"
    assert engine.url.database == "SALES/PUBLIC"
    assert with_installed_driver("snowflake://account/SALES") == "snowflake://account/SALES"


def test_a_driver_that_is_not_installed_is_named_in_the_error():
    with pytest.raises(ConnectionError) as error:
        ConnectionService.validate_and_connect(f"mssql+pyodbc://{LOGIN}@db/shop")

    message = str(error.value)
    assert "'pyodbc' is not installed" in message
    assert "without a driver, for example 'mssql://" in message


def test_sql_server_sessions_roll_back_instead_of_committing():
    """SQL Server has no read-only session switch, so nothing is ever kept."""
    calls = []
    dbapi_connection = SimpleNamespace(
        commit=lambda: calls.append("commit"), rollback=lambda: calls.append("rollback")
    )

    read_only_engine(f"mssql://{LOGIN}@db/shop").dialect.do_commit(dbapi_connection)

    assert calls == ["rollback"]


def test_sql_server_built_in_schemas_are_hidden():
    assert _is_user_schema("dbo", "mssql")
    assert _is_user_schema("sales", "mssql")
    for name in ("db_owner", "db_datareader", "guest", "sys", "INFORMATION_SCHEMA"):
        assert not _is_user_schema(name, "mssql"), name
    # The same names are ordinary schemas in other databases.
    assert _is_user_schema("guest", "postgresql")
    assert _is_user_schema("db_archive", "postgresql")
