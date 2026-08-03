"""Parquet reading through DuckDB, keeping the original column names."""

from __future__ import annotations

from .db import sql_str
from .errors import ImportProblem

_INTEGERS = {"TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UTINYINT", "USMALLINT", "UINTEGER",
             "UBIGINT", "UHUGEINT"}


def _top_level_names(con, path: str) -> list[str]:
    rows = con.execute(f"SELECT name, num_children FROM parquet_schema({sql_str(path)})").fetchall()
    names: list[str] = []
    position = 1

    def skip(index: int) -> int:
        children = rows[index][1] or 0
        index += 1
        for _ in range(children):
            index = skip(index)
        return index

    while position < len(rows):
        names.append(rows[position][0])
        position = skip(position)
    return names


def _kind(duck_type: str) -> str:
    if duck_type in _INTEGERS:
        return "integer"
    if duck_type in ("FLOAT", "DOUBLE") or duck_type.startswith("DECIMAL"):
        return "decimal"
    if duck_type == "BOOLEAN":
        return "boolean"
    if duck_type == "DATE" or duck_type.startswith("TIMESTAMP"):
        return "date"
    return "text"


def _expression(column: str, duck_type: str) -> str:
    """Canonical text for one column."""
    if duck_type in _INTEGERS:
        return f"{column}::VARCHAR"
    if duck_type in ("FLOAT", "DOUBLE"):
        return f"regexp_replace({column}::VARCHAR, '\\.0$', '')"
    if duck_type.startswith("DECIMAL"):
        text = f"{column}::VARCHAR"
        return f"CASE WHEN contains({text}, '.') THEN rtrim(rtrim({text}, '0'), '.') ELSE {text} END"
    if duck_type == "BOOLEAN":
        return f"upper({column}::VARCHAR)"
    if duck_type.startswith("TIMESTAMP"):
        return f"regexp_replace({column}::VARCHAR, ' 00:00:00(\\+00)?$', '')"
    return f"nullif({column}::VARCHAR, '')"


def read_parquet(con, path: str) -> dict:
    """Create table ``raw`` in ``con`` and describe it."""
    import duckdb

    try:
        described = con.execute(f"DESCRIBE SELECT * FROM read_parquet({sql_str(path)})").fetchall()
        names = _top_level_names(con, path)
        if len(names) != len(described):
            names = [d[0] for d in described]
        unique = [d[0] for d in described]
        numbered = not any(n.lower() == "file_row_number" for n in unique)
        source = f"read_parquet({sql_str(path)}{', file_row_number=true' if numbered else ''})"
        row = "file_row_number + 1" if numbered else "row_number() OVER ()"
        select = [f"({row})::BIGINT AS __row"]
        for index, (column, duck_type, *_) in enumerate(described):
            quoted = '"' + column.replace('"', '""') + '"'
            select.append(f"{_expression(quoted, duck_type)} AS c{index}")
        con.execute(f"CREATE TABLE raw AS SELECT {', '.join(select)} FROM {source}")
    except duckdb.InterruptException:
        raise
    except duckdb.Error as error:
        raise ImportProblem("This Parquet file cannot be read",
                            f"It may be damaged or use an unsupported feature. {str(error).splitlines()[0][:200]}"
                            ) from None
    kinds = [_kind(d[1]) for d in described]
    return {"headers": names, "width": len(names), "kinds": kinds,
            "rows": con.execute("SELECT count(*) FROM raw").fetchone()[0]}
