"""DuckDB execution engine loading 8 relational Olist tables cleanly without fan-out."""

from __future__ import annotations

from pathlib import Path
from typing import Dict
import duckdb
import pandas as pd

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def build_sla_warehouse(
    tables: Dict[str, pd.DataFrame],
    db_path: str = ":memory:",
    sql_dir: Path = SQL_DIR,
) -> duckdb.DuckDBPyConnection:
    """Load all 8 Olist tables into DuckDB, enforce grain mart, and build bottleneck views."""
    con = duckdb.connect(db_path)
    for name, df in tables.items():
        con.register(f"tmp_{name}", df)
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM tmp_{name}")
        con.unregister(f"tmp_{name}")

    con.execute((Path(sql_dir) / "01_clean_grain_mart.sql").read_text(encoding="utf-8"))
    con.execute((Path(sql_dir) / "02_sla_bottleneck_queries.sql").read_text(encoding="utf-8"))
    return con
