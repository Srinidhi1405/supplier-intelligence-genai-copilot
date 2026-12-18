"""Read-only analytical SQLite database engine with SQL validation guardrails."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import DATA_DIR

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|PRAGMA|REPLACE|VACUUM|REINDEX|TRUNCATE)\b",
    re.IGNORECASE,
)

SUPPLEMENTARY_CSVS: dict[str, str] = {
    "supplier_scorecard": "supplier_scorecard.csv",
    "sourcing_allocation_strategies": "sourcing_allocation_strategies.csv",
    "scenario_simulation_results": "scenario_simulation_results.csv",
    "scenarios_definition": "scenarios_definition.csv",
    "supplier_kpi_summary": "supplier_kpi_summary.csv",
}


@dataclass
class SQLResult:
    """Structured result from a validated read-only SQL query."""

    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    error: str | None = None


class ProcurementDatabase:
    """Sandboxed in-memory SQLite engine backed by procurement.db and GSSM analytical CSVs."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = data_dir
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._load_tables()

    def _load_tables(self) -> None:
        """Load core star-schema tables from procurement.db plus supplementary GSSM tables."""
        db_path = self.data_dir / "procurement.db"
        if db_path.exists():
            src_conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            try:
                src_conn.backup(self.conn)
            finally:
                src_conn.close()
        else:
            pd.read_csv(self.data_dir / "suppliers.csv").to_sql(
                "dim_suppliers", self.conn, if_exists="replace", index=False
            )
            pd.read_csv(self.data_dir / "purchase_orders.csv").to_sql(
                "fact_purchase_orders", self.conn, if_exists="replace", index=False
            )

        for table_name, filename in SUPPLEMENTARY_CSVS.items():
            csv_path = self.data_dir / filename
            if csv_path.exists():
                df = pd.read_csv(csv_path)
                df.to_sql(table_name, self.conn, if_exists="replace", index=False)

    @staticmethod
    def validate_sql(raw_sql: str, max_rows: int = 200) -> str:
        """Strip markdown fences and enforce strict read-only single-statement SQLite rules."""
        cleaned = raw_sql.strip()
        cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
        # Remove SQL line comments for safety inspection while preserving readable query
        no_comments = re.sub(r"--[^\n]*", "", cleaned)
        no_comments = re.sub(r"/\*.*?\*/", "", no_comments, flags=re.DOTALL).strip()

        if not no_comments:
            raise ValueError("SQL query is empty.")

        stripped_semicolon = no_comments.rstrip(";").strip()
        if ";" in stripped_semicolon:
            raise ValueError("Multi-statement SQL queries are blocked for security.")

        if not re.match(r"^(SELECT|WITH)\b", stripped_semicolon, flags=re.IGNORECASE):
            raise ValueError("Only read-only SELECT or WITH queries are permitted.")

        match = FORBIDDEN_SQL_PATTERN.search(stripped_semicolon)
        if match:
            raise ValueError(f"Blocked forbidden SQL keyword: {match.group(1).upper()}")

        final_sql = cleaned.rstrip(";").strip()
        if not re.search(r"\bLIMIT\s+\d+\b", final_sql, flags=re.IGNORECASE):
            final_sql = f"{final_sql}\nLIMIT {max_rows}"
        return final_sql

    def execute_sql(self, raw_sql: str, max_rows: int = 200) -> SQLResult:
        """Validate and execute a read-only SQLite query."""
        try:
            safe_sql = self.validate_sql(raw_sql, max_rows=max_rows)
        except ValueError as exc:
            return SQLResult(sql=raw_sql, columns=[], rows=[], row_count=0, error=str(exc))

        try:
            cursor = self.conn.execute(safe_sql)
            columns = [desc[0] for desc in (cursor.description or [])]
            fetched = cursor.fetchall()
            rows = [dict(row) for row in fetched]
            return SQLResult(
                sql=safe_sql,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                error=None,
            )
        except sqlite3.Error as exc:
            return SQLResult(sql=safe_sql, columns=[], rows=[], row_count=0, error=f"SQLite error: {exc}")

    def get_schema_prompt(self) -> str:
        """Return compact, accurate SQLite schema documentation for Text-to-SQL generation."""
        tables = [
            "dim_suppliers",
            "fact_purchase_orders",
            "supplier_kpi_summary",
            "supplier_scorecard",
            "sourcing_allocation_strategies",
            "scenarios_definition",
            "scenario_simulation_results",
        ]
        lines = ["SQLite Database Schema (read-only):"]
        for table in tables:
            cols = self.conn.execute(f"PRAGMA table_info({table})").fetchall()
            if not cols:
                continue
            col_defs = ", ".join(f"{c['name']} ({c['type'] or 'TEXT'})" for c in cols)
            lines.append(f"- {table}: {col_defs}")

        lines.append(
            "\nImportant SQLite notes:"
            "\n- fact_purchase_orders.quarter values: 'Q1-2025', 'Q2-2025', 'Q3-2025', 'Q4-2025'."
            "\n- fact_purchase_orders.on_time_in_full and expedited_flag are booleans stored as 0/1 (use = 1 or = 0)."
            "\n- fact_purchase_orders.freight_mode values: 'Ocean' or 'Air Expedited'."
            "\n- Use SUM(total_po_tco) * 1.0 / SUM(delivered_qty) for weighted landed TCO per unit."
            "\n- Use (SUM(defect_qty) * 1000000.0) / SUM(delivered_qty) for weighted defect DPPM."
        )
        return "\n".join(lines)

    def get_overview(self) -> dict[str, Any]:
        """Return live KPIs and reference tables for the dashboard header and explorer."""
        summary_row = self.conn.execute(
            """
            SELECT
                COUNT(*) AS total_pos,
                SUM(delivered_qty) AS total_units_delivered,
                ROUND(SUM(total_po_tco) / 1000000.0, 2) AS historical_tco_spend_m,
                ROUND(SUM(total_purchase_cost) / 1000000.0, 2) AS historical_fob_spend_m,
                ROUND(AVG(lead_time_days), 1) AS avg_lead_time_days,
                ROUND(100.0 * SUM(CASE WHEN on_time_in_full = 1 THEN 1 ELSE 0 END) / COUNT(*), 1) AS overall_otif_pct,
                ROUND((SUM(defect_qty) * 1000000.0) / SUM(delivered_qty), 0) AS overall_dppm
            FROM fact_purchase_orders
            """
        ).fetchone()

        strategies = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM sourcing_allocation_strategies ORDER BY strategy_name"
            ).fetchall()
        ]
        scorecard = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM supplier_scorecard ORDER BY rank ASC"
            ).fetchall()
        ]
        kpi_summary = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM supplier_kpi_summary ORDER BY avg_effective_tco_per_unit ASC"
            ).fetchall()
        ]
        suppliers = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM dim_suppliers ORDER BY supplier_id ASC"
            ).fetchall()
        ]
        scenarios = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM scenarios_definition ORDER BY scenario_id ASC"
            ).fetchall()
        ]

        return {
            "kpis": dict(summary_row) if summary_row else {},
            "strategies": strategies,
            "scorecard": scorecard,
            "kpi_summary": kpi_summary,
            "suppliers": suppliers,
            "scenarios": scenarios,
        }
