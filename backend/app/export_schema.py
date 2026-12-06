"""Writes the CREATE TABLE scripts (sql/schema_sqlserver.sql, sql/schema_postgresql.sql) from the models.

    python -m app.export_schema
"""
import os

from sqlalchemy.dialects import mssql, postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from . import models  # noqa: F401  (registers the tables)
from .database import Base


def build(dialect) -> str:
    parts = []
    for table in Base.metadata.sorted_tables:
        parts.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
        for index in sorted(table.indexes, key=lambda i: i.name or ""):
            parts.append(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
    return "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    os.makedirs("sql", exist_ok=True)
    for name, dialect, header in (
        ("sql/schema_sqlserver.sql", mssql.dialect(), "-- SQL Server schema (generated from app/models.py)"),
        ("sql/schema_postgresql.sql", postgresql.dialect(), "-- PostgreSQL schema (generated from app/models.py)"),
    ):
        with open(name, "w", encoding="utf-8") as fh:
            fh.write(header + "\n-- Do not edit by hand: change app/models.py and run `python -m app.export_schema`.\n\n" + build(dialect))
        print("wrote", name)
