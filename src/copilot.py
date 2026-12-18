"""Agentic GenAI Copilot orchestrating Intent Routing, Text-to-SQL, RAG, and What-If Simulation."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from src.config import LLMConfig
from src.database import ProcurementDatabase, SQLResult
from src.llm_client import LLMClient
from src.rag_engine import ProcurementRAG, RetrievedChunk
from src.simulator import SimulationParams, SourcingSimulator

SQL_SYSTEM_PROMPT = """You are an expert SQLite Data Analyst for Global Sourcing & Supply Management (GSSM).
Given the SQLite schema below and a user question, output ONLY a single valid read-only SQLite SELECT (or WITH) query.
No markdown explanations, no prose—just the SQL query.
Rules:
1. Only use tables and columns from the schema.
2. Never use INSERT, UPDATE, DELETE, DROP, ALTER, or PRAGMA.
3. Always include human-readable labels (e.g., supplier_name, country) and ROUND(..., 2) on decimals.
4. Limit detailed row listings to 25 rows.
"""

SYNTHESIS_SYSTEM_PROMPT = """You are the GSSM Supplier Intelligence GenAI Copilot for Apollo Pro 6.3" LTPO OLED Display procurement ($500M+ annual spend, 12M units/year, 1,450 historical POs across 6 Tier-1 suppliers).
Answer the user's question concisely like a Principal Global Sourcing Manager presenting to a VP of Operations.
STRICT GROUNDING RULES:
- Cite ONLY facts, numbers, and metrics present in the provided SQL Results, Simulator Outputs, or Knowledge Base Excerpts.
- Never invent or extrapolate unprinted numbers.
- Include short inline source citations like [SQL: fact_purchase_orders], [EXECUTIVE_SOURCING_MEMO.md], or [What-If Simulator].
- Use clean Markdown bullet points and bold key figures."""


@dataclass
class CopilotResponse:
    """Complete structured response returned by the copilot pipeline."""

    answer: str
    intent: str
    mode: str
    model: str
    latency_ms: int
    sql_query: str | None = None
    sql_columns: list[str] = field(default_factory=list)
    sql_rows: list[dict[str, Any]] = field(default_factory=list)
    sql_error: str | None = None
    citations: list[dict[str, Any]] = field(default_factory=list)
    simulation: dict[str, Any] | None = None
    chart_spec: dict[str, Any] | None = None
    llm_warning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "intent": self.intent,
            "mode": self.mode,
            "model": self.model,
            "latency_ms": self.latency_ms,
            "sql_query": self.sql_query,
            "sql_columns": self.sql_columns,
            "sql_rows": self.sql_rows,
            "sql_error": self.sql_error,
            "citations": self.citations,
            "simulation": self.simulation,
            "chart_spec": self.chart_spec,
            "llm_warning": self.llm_warning,
        }


class SupplierCopilot:
    """Hybrid Text-to-SQL + RAG + What-If Simulation Copilot for Supplier Intelligence."""

    def __init__(
        self,
        db: ProcurementDatabase | None = None,
        rag: ProcurementRAG | None = None,
        simulator: SourcingSimulator | None = None,
    ) -> None:
        self.db = db or ProcurementDatabase()
        self.rag = rag or ProcurementRAG()
        self.simulator = simulator or SourcingSimulator()

    @staticmethod
    def classify_intent(question: str) -> str:
        """Route incoming natural-language query to SQL, Simulator, RAG, or Hybrid."""
        q = question.lower()

        has_custom_split = bool(
            re.search(r"\d+(?:\.\d+)?\s*%\s*(?:to|for|with|on)?\s*(?:vanguard|apex|lumina|kestrel|solaria|zenith|taiwan|korea|japan|china|vietnam|malaysia)", q)
            or re.search(r"\b(?:vanguard|apex|lumina|kestrel|solaria|zenith|taiwan|korea|japan|china|vietnam|malaysia)\s*(?:at|to|:)?\s*\d+(?:\.\d+)?\s*%", q)
        )
        is_what_if = (
            has_custom_split
            or "what if" in q
            or "simulate" in q
            or "custom mix" in q
            or "shift allocation" in q
            or ("tariff" in q and ("hike" in q or "increase" in q or "to 25%" in q or "15%" in q) and "what" in q)
        )
        if is_what_if:
            return "simulation_what_if"

        rag_signals = (
            "why",
            "recommend",
            "roadmap",
            "implementation",
            "plan",
            "memo",
            "formula",
            "rationale",
            "strategy d",
            "strategy e",
            "china+1",
            "trap",
            "rejected",
            "how is tco",
            "explain",
        )
        sql_signals = (
            "how many",
            "total",
            "average",
            "avg",
            "rank",
            "top",
            "lowest",
            "highest",
            "compare",
            "quarter",
            "q1",
            "q2",
            "q3",
            "q4",
            "po ",
            "purchase order",
            "expedite",
            "air freight",
            "lead time",
            "otif",
            "dppm",
            "defect",
            "scrap",
            "tariff",
            "holding",
            "capacity",
            "utilization",
            "scorecard",
            "spend",
            "tco",
            "scenario",
            "breakdown",
        )

        has_rag = any(sig in q for sig in rag_signals)
        has_sql = any(sig in q for sig in sql_signals)

        if has_rag and has_sql:
            return "hybrid"
        if has_sql:
            return "sql_analytics"
        if has_rag:
            return "strategy_rag"
        return "hybrid"

    @staticmethod
    def _extract_supplier_filter(question: str) -> str | None:
        q = question.lower()
        mapping = {
            "apex": "Apex Display Technologies",
            "korea": "Apex Display Technologies",
            "lumina": "Lumina MicroOptics",
            "japan": "Lumina MicroOptics",
            "vanguard": "Vanguard Optoelectronics",
            "taiwan": "Vanguard Optoelectronics",
            "kestrel": "Kestrel Panel Dynamics",
            "china": "Kestrel Panel Dynamics",
            "solaria": "Solaria Micro-Devices",
            "vietnam": "Solaria Micro-Devices",
            "zenith": "Zenith Semiconductor Display",
            "malaysia": "Zenith Semiconductor Display",
        }
        matches = {name for key, name in mapping.items() if key in q}
        if len(matches) == 1:
            return next(iter(matches))
        return None

    def _plan_deterministic_sql(self, question: str) -> str:
        """Semantic SQL planner covering core GSSM dashboard & PO analytics queries."""
        q = question.lower()
        supplier_filter = self._extract_supplier_filter(question)
        where_sup = f"WHERE s.supplier_name = '{supplier_filter}'" if supplier_filter else ""

        if any(k in q for k in ("expedit", "air freight", "air spend", "waste")):
            return f"""
            SELECT
                s.supplier_name,
                s.country,
                COUNT(CASE WHEN f.freight_mode = 'Air Expedited' THEN 1 END) AS expedited_pos,
                COUNT(f.po_number) AS total_pos,
                ROUND(100.0 * SUM(CASE WHEN f.expedited_flag = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS expedited_pct,
                ROUND(SUM(CASE WHEN f.freight_mode = 'Air Expedited' THEN f.total_freight_cost ELSE 0 END) / 1000000.0, 2) AS air_freight_spend_m,
                ROUND((SUM(CASE WHEN f.freight_mode = 'Air Expedited' THEN f.total_freight_cost ELSE 0 END) -
                       SUM(CASE WHEN f.freight_mode = 'Air Expedited' THEN f.delivered_qty ELSE 0 END) * s.standard_freight_per_unit) / 1000000.0, 2) AS expedite_premium_waste_m
            FROM dim_suppliers s
            JOIN fact_purchase_orders f ON s.supplier_id = f.supplier_id
            {where_sup}
            GROUP BY s.supplier_id, s.supplier_name, s.country, s.standard_freight_per_unit
            ORDER BY expedite_premium_waste_m DESC
            """

        if any(k in q for k in ("quarter", "q1", "q2", "q3", "q4", "trend", "drift", "ramp")):
            return f"""
            SELECT
                s.supplier_name,
                f.quarter,
                COUNT(*) AS po_count,
                SUM(f.delivered_qty) AS units_delivered,
                ROUND(AVG(f.lead_time_days), 1) AS avg_lead_time_days,
                ROUND(100.0 * SUM(CASE WHEN f.on_time_in_full = 1 THEN 1 ELSE 0 END) / COUNT(*), 1) AS otif_pct,
                ROUND((SUM(f.defect_qty) * 1000000.0) / SUM(f.delivered_qty), 0) AS weighted_dppm
            FROM fact_purchase_orders f
            JOIN dim_suppliers s ON f.supplier_id = s.supplier_id
            {where_sup}
            GROUP BY s.supplier_name, f.quarter
            ORDER BY s.supplier_name, f.quarter
            """

        if any(k in q for k in ("breakdown", "element", "component", "freight", "tariff", "holding", "inspection", "scrap", "hidden")):
            return f"""
            SELECT
                s.supplier_name,
                s.country,
                ROUND(AVG(f.unit_quoted_price), 2) AS quoted_fob,
                ROUND(SUM(f.total_freight_cost) / SUM(f.delivered_qty), 2) AS freight_per_unit,
                ROUND(SUM(f.tariff_duty_cost) / SUM(f.delivered_qty), 2) AS tariff_per_unit,
                ROUND(SUM(f.inspection_cost) / SUM(f.delivered_qty), 2) AS inspection_per_unit,
                ROUND(SUM(f.defect_scrap_cost) / SUM(f.delivered_qty), 2) AS scrap_per_unit,
                ROUND(SUM(f.inventory_holding_cost) / SUM(f.delivered_qty), 2) AS holding_per_unit,
                ROUND(SUM(f.total_po_tco) / SUM(f.delivered_qty), 2) AS landed_tco_per_unit,
                ROUND((SUM(f.total_po_tco) / SUM(f.delivered_qty)) - AVG(f.unit_quoted_price), 2) AS hidden_delta
            FROM dim_suppliers s
            JOIN fact_purchase_orders f ON s.supplier_id = f.supplier_id
            {where_sup}
            GROUP BY s.supplier_id, s.supplier_name, s.country
            ORDER BY hidden_delta DESC
            """

        if any(k in q for k in ("strategy", "strategies", "allocation", "saving", "incumbent", "strategy a", "strategy b", "strategy c", "strategy d", "strategy e")):
            return """
            SELECT
                strategy_name,
                blended_quoted_price,
                blended_tco_per_unit,
                hidden_tco_premium,
                blended_dppm,
                blended_otd_pct,
                tooling_nre_spend_m,
                total_enterprise_cost_m,
                net_savings_vs_incumbent_m,
                risk_index
            FROM sourcing_allocation_strategies
            ORDER BY net_savings_vs_incumbent_m DESC
            """

        if any(k in q for k in ("scenario", "stress", "surge", "bottleneck", "scn-")):
            scn_filter = ""
            for sid in ("SCN-1", "SCN-2", "SCN-3", "SCN-4"):
                if sid.lower() in q:
                    scn_filter = f"WHERE scenario_id = '{sid}'"
                    break
            return f"""
            SELECT
                scenario_id,
                scenario_name,
                supplier_name,
                country,
                annual_volume_needed,
                scenario_unit_tco,
                total_spend_millions,
                capacity_utilization_pct,
                capacity_breached
            FROM scenario_simulation_results
            {scn_filter}
            ORDER BY scenario_id, total_spend_millions ASC
            """

        if any(k in q for k in ("capacity", "utilization", "surge", "breach")):
            return """
            SELECT
                supplier_id,
                supplier_name,
                country,
                monthly_capacity_units,
                (monthly_capacity_units * 12) AS annual_capacity,
                ROUND(12000000.0 / (monthly_capacity_units * 12) * 100.0, 1) AS baseline_12m_util_pct,
                ROUND(15000000.0 / (monthly_capacity_units * 12) * 100.0, 1) AS surge_15m_util_pct
            FROM dim_suppliers
            ORDER BY surge_15m_util_pct DESC
            """

        if any(k in q for k in ("scorecard", "rank", "composite", "esg", "score")):
            return """
            SELECT
                rank,
                supplier_name,
                country,
                quoted_price,
                effective_tco,
                defect_dppm,
                otd_pct,
                score_cost,
                score_quality,
                score_delivery,
                score_capacity,
                score_geopolitical_esg,
                composite_sourcing_score
            FROM supplier_scorecard
            ORDER BY rank ASC
            """

        if any(k in q for k in ("dppm", "defect", "quality", "yield", "otif", "delivery", "lead time", "late")):
            order_col = "weighted_dppm ASC" if any(k in q for k in ("dppm", "defect", "quality", "yield")) else "otif_pct DESC"
            return f"""
            SELECT
                s.supplier_name,
                s.country,
                COUNT(f.po_number) AS total_pos,
                SUM(f.delivered_qty) AS units_delivered,
                SUM(f.defect_qty) AS defect_units,
                ROUND((SUM(f.defect_qty) * 1000000.0) / SUM(f.delivered_qty), 0) AS weighted_dppm,
                ROUND(100.0 * (1.0 - (SUM(f.defect_qty) * 1.0 / SUM(f.delivered_qty))), 3) AS quality_yield_pct,
                ROUND(AVG(f.lead_time_days), 1) AS avg_lead_time_days,
                ROUND(100.0 * SUM(CASE WHEN f.on_time_in_full = 1 THEN 1 ELSE 0 END) / COUNT(*), 1) AS otif_pct
            FROM dim_suppliers s
            JOIN fact_purchase_orders f ON s.supplier_id = f.supplier_id
            {where_sup}
            GROUP BY s.supplier_id, s.supplier_name, s.country
            ORDER BY {order_col}
            """

        if any(k in q for k in ("worst po", "expensive po", "delayed po", "highest tco po", "purchase order", "po-2025")):
            return f"""
            SELECT
                f.po_number,
                s.supplier_name,
                f.quarter,
                f.delivered_qty,
                f.lead_time_days,
                f.lead_time_variance_days,
                f.defect_dppm,
                f.freight_mode,
                ROUND(f.unit_quoted_price, 2) AS quoted_price,
                ROUND(f.effective_tco_per_unit, 2) AS effective_tco_per_unit,
                ROUND(f.total_po_tco, 2) AS total_po_tco
            FROM fact_purchase_orders f
            JOIN dim_suppliers s ON f.supplier_id = s.supplier_id
            {where_sup}
            ORDER BY f.effective_tco_per_unit DESC
            LIMIT 15
            """

        # Default executive supplier rollup
        return f"""
        SELECT
            s.supplier_id,
            s.supplier_name,
            s.country,
            COUNT(f.po_number) AS total_pos,
            SUM(f.delivered_qty) AS total_units_delivered,
            ROUND(AVG(f.unit_quoted_price), 2) AS quoted_fob,
            ROUND(SUM(f.total_po_tco) / SUM(f.delivered_qty), 2) AS landed_tco,
            ROUND((SUM(f.total_po_tco) / SUM(f.delivered_qty)) - AVG(f.unit_quoted_price), 2) AS hidden_tco_delta,
            ROUND((SUM(f.defect_qty) * 1000000.0) / SUM(f.delivered_qty), 0) AS weighted_dppm,
            ROUND(100.0 * SUM(CASE WHEN f.on_time_in_full = 1 THEN 1 ELSE 0 END) / COUNT(*), 1) AS otif_pct,
            ROUND(SUM(f.total_po_tco) / 1000000.0, 2) AS total_tco_spend_m
        FROM dim_suppliers s
        JOIN fact_purchase_orders f ON s.supplier_id = f.supplier_id
        {where_sup}
        GROUP BY s.supplier_id, s.supplier_name, s.country
        ORDER BY landed_tco ASC
        """

    def _run_text_to_sql(self, question: str, llm: LLMClient) -> tuple[SQLResult, str | None]:
        """Generate and execute SQL via LLM (with auto-repair retry) or deterministic fallback."""
        warning: str | None = None
        if llm.active_provider() != "builtin":
            schema_prompt = self.db.get_schema_prompt()
            resp = llm.generate(
                SQL_SYSTEM_PROMPT,
                f"{schema_prompt}\n\nUser Question: {question}",
                temperature=0.0,
                max_tokens=500,
            )
            if not resp.error and resp.text:
                result = self.db.execute_sql(resp.text)
                if result.error:
                    # Single self-correction loop
                    repair_resp = llm.generate(
                        SQL_SYSTEM_PROMPT,
                        f"{schema_prompt}\n\nPrevious SQL:\n{resp.text}\n\nSQLite Error: {result.error}\nFix the SQL query for: {question}",
                        temperature=0.0,
                        max_tokens=500,
                    )
                    if not repair_resp.error and repair_resp.text:
                        repaired = self.db.execute_sql(repair_resp.text)
                        if not repaired.error:
                            return repaired, None
                else:
                    return result, None
            warning = resp.error or "LLM SQL generation fell back to semantic SQL planner."

        fallback_sql = self._plan_deterministic_sql(question)
        return self.db.execute_sql(fallback_sql), warning

    @staticmethod
    def _build_chart_spec(
        sql_res: SQLResult | None,
        simulation: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Build a Chart.js-ready dataset from SQL results or simulation breakdown."""
        if simulation and simulation.get("suppliers"):
            sups = simulation["suppliers"]
            return {
                "type": "bar",
                "title": "Simulated Mix: Unit Landed TCO vs Capacity Utilization %",
                "labels": [s["supplier_name"].split()[0] for s in sups],
                "datasets": [
                    {
                        "label": "Unit Landed TCO ($)",
                        "data": [s["unit_tco"] for s in sups],
                        "color": "#2997ff",
                    },
                    {
                        "label": "Capacity Utilization (%)",
                        "data": [s["capacity_utilization_pct"] for s in sups],
                        "color": "#30d158",
                    },
                ],
            }

        if not sql_res or sql_res.error or not sql_res.rows:
            return None

        rows = sql_res.rows
        cols = sql_res.columns
        label_col = next(
            (c for c in ("supplier_name", "strategy_name", "quarter", "po_number", "scenario_name") if c in cols),
            None,
        )
        if not label_col or len(rows) < 2:
            return None

        # Avoid cluttered charts on multi-quarter multi-supplier tables
        if "supplier_name" in cols and "quarter" in cols and len(rows) > 8:
            labels = [f"{r['supplier_name'].split()[0]} {r['quarter']}" for r in rows[:16]]
        else:
            labels = [str(r[label_col])[:28] for r in rows[:12]]

        preferred_metrics = [
            ("quoted_fob", "Quoted FOB ($)", "#636366"),
            ("landed_tco", "Landed TCO ($)", "#2997ff"),
            ("landed_tco_per_unit", "Landed TCO ($)", "#2997ff"),
            ("blended_quoted_price", "Blended Quoted FOB ($)", "#636366"),
            ("blended_tco_per_unit", "Blended TCO ($)", "#2997ff"),
            ("net_savings_vs_incumbent_m", "Net Savings ($M)", "#30d158"),
            ("weighted_dppm", "Defect Rate (DPPM)", "#ff453a"),
            ("otif_pct", "OTIF Delivery (%)", "#30d158"),
            ("composite_sourcing_score", "Composite Score", "#2997ff"),
            ("expedite_premium_waste_m", "Expedite Waste ($M)", "#ffd60a"),
            ("surge_15m_util_pct", "15M Surge Utilization (%)", "#ffd60a"),
            ("total_spend_millions", "Scenario Spend ($M)", "#2997ff"),
        ]
        datasets = []
        for col_name, display_label, color in preferred_metrics:
            if col_name in cols and len(datasets) < 2:
                datasets.append(
                    {
                        "label": display_label,
                        "data": [float(r[col_name] or 0) for r in rows[: len(labels)]],
                        "color": color,
                    }
                )

        if not datasets:
            return None

        return {
            "type": "bar",
            "title": f"Analytics View ({label_col.replace('_', ' ').title()})",
            "labels": labels,
            "datasets": datasets,
        }

    @staticmethod
    def _format_markdown_table(columns: list[str], rows: list[dict[str, Any]], max_rows: int = 10) -> str:
        if not columns or not rows:
            return "_No matching rows returned._"
        subset = rows[:max_rows]
        header = "| " + " | ".join(columns) + " |"
        sep = "| " + " | ".join("---" for _ in columns) + " |"
        body = []
        for r in subset:
            vals = []
            for c in columns:
                v = r.get(c, "")
                if isinstance(v, float):
                    vals.append(f"{v:,.2f}")
                elif isinstance(v, int):
                    vals.append(f"{v:,}")
                else:
                    vals.append(str(v))
            body.append("| " + " | ".join(vals) + " |")
        table = "\n".join([header, sep, *body])
        if len(rows) > max_rows:
            table += f"\n\n_Showing top {max_rows} of {len(rows)} rows (see Data Table in trace for full output)._"
        return table

    def _synthesize_offline_answer(
        self,
        question: str,
        intent: str,
        sql_res: SQLResult | None,
        chunks: list[RetrievedChunk],
        simulation: dict[str, Any] | None,
    ) -> str:
        """Synthesize a crisp, grounded executive answer directly from tool outputs."""
        parts: list[str] = []

        if simulation:
            s = simulation["summary"]
            inp = simulation["inputs"]
            alloc_str = ", ".join(f"{sup['supplier_name']} ({sup['share_pct']}%)" for sup in simulation["suppliers"])
            cap_flag = (
                "CRITICAL: One or more suppliers exceed 100% annual capacity!"
                if s["capacity_breached"]
                else "All allocated suppliers remain within 100% annual capacity."
            )
            parts.append(
                f"### What-If Sourcing Simulation Results\n"
                f"**Allocation Mix:** {alloc_str} | **Demand:** {inp['annual_demand_units']:,} units/yr\n\n"
                f"- **Blended Quoted FOB:** `${s['blended_quoted_fob']:.2f}/unit` -> **Blended Landed TCO:** `${s['blended_landed_tco']:.2f}/unit` (`+${s['hidden_tco_premium']:.2f}` hidden cost)\n"
                f"- **Total Enterprise Cost:** `${s['total_enterprise_cost_m']:.2f}M` (includes `${s['tooling_nre_m']:.1f}M` Tooling NRE)\n"
                f"- **Net Savings vs Incumbent (100% Apex):** `{'+' if s['net_savings_vs_incumbent_m'] >= 0 else ''}${s['net_savings_vs_incumbent_m']:.2f}M`\n"
                f"- **Quality & Delivery:** `{s['blended_dppm']:,} DPPM` | `{s['blended_otd_pct']:.1f}% OTIF` | **Risk Index:** `{s['risk_index']}/100`\n"
                f"- **Capacity Check:** {cap_flag} `[What-If Simulator]`"
            )

        if sql_res and not sql_res.error and sql_res.rows:
            rows = sql_res.rows
            # Add executive highlight sentence based on returned columns
            first = rows[0]
            highlight = ""
            if "hidden_delta" in first and len(rows) > 1:
                highlight = (
                    f"**Key Finding:** `{first['supplier_name']}` has the largest hidden TCO penalty at "
                    f"`+${first['hidden_delta']:.2f}/unit` (Quoted `${first['quoted_fob']:.2f}` -> Landed `${first['landed_tco_per_unit']:.2f}`), "
                    f"driven by tariff (`${first['tariff_per_unit']:.2f}`), freight (`${first['freight_per_unit']:.2f}`), "
                    f"and holding/scrap/inspection costs `[SQL: procurement.db]`."
                )
            elif "net_savings_vs_incumbent_m" in first:
                rec = next((r for r in rows if "Strategy D" in str(r.get("strategy_name", ""))), first)
                highlight = (
                    f"**Strategy Comparison:** `{rec['strategy_name']}` achieves `${rec['total_enterprise_cost_m']:.2f}M` "
                    f"total spend (`+${rec['net_savings_vs_incumbent_m']:.2f}M` net savings vs incumbent) with "
                    f"`{rec['blended_dppm']:,} DPPM` and Risk Index `{rec['risk_index']}/100` `[SQL: sourcing_allocation_strategies]`."
                )
            elif "expedite_premium_waste_m" in first:
                highlight = (
                    f"**Air Expedite Impact:** `{first['supplier_name']}` accounts for `${first['expedite_premium_waste_m']:.2f}M` "
                    f"in emergency air freight premium waste across `{first['expedited_pos']}` expedited POs (`{first['expedited_pct']}%` of shipments) `[SQL: fact_purchase_orders]`."
                )
            elif "landed_tco" in first:
                highlight = (
                    f"**Lowest Landed TCO:** `{first['supplier_name']}` ({first['country']}) leads at `${first['landed_tco']:.2f}/unit` "
                    f"across `{first['total_pos']}` POs (`{first['weighted_dppm']:,} DPPM`, `{first['otif_pct']}% OTIF`) `[SQL: procurement.db]`."
                )

            table_md = self._format_markdown_table(sql_res.columns, rows)
            parts.append(
                (f"{highlight}\n\n" if highlight else "")
                + f"**Live Database Query Output ({sql_res.row_count} rows):**\n\n{table_md}"
            )

        if chunks and (intent in {"strategy_rag", "hybrid"} or not parts):
            top = chunks[0].chunk
            excerpt_lines = [line for line in top.content.splitlines() if line.strip() and not line.startswith("```")][:6]
            parts.append(
                f"**Sourcing Knowledge Context (`{top.source}` — {top.section}):**\n"
                + "\n".join(f"> {ln}" for ln in excerpt_lines)
            )
            if len(chunks) > 1 and intent == "strategy_rag":
                second = chunks[1].chunk
                sec_lines = [line for line in second.content.splitlines() if line.strip()][:4]
                parts.append(
                    f"**Additional Reference (`{second.source}` — {second.section}):**\n"
                    + "\n".join(f"> {ln}" for ln in sec_lines)
                )

        if not parts:
            return (
                "I could not find matching records for that question. Try asking about supplier TCO, "
                "Kestrel's hidden cost trap, Strategy D vs Strategy E, quarterly OTIF trends, or simulate a custom supplier split."
            )
        return "\n\n".join(parts)

    def ask(self, question: str, llm_override: LLMConfig | None = None) -> CopilotResponse:
        """Execute the full GenAI pipeline for a natural-language question."""
        start = time.perf_counter()
        llm = LLMClient(llm_override or LLMConfig())
        intent = self.classify_intent(question)

        sql_res: SQLResult | None = None
        simulation: dict[str, Any] | None = None
        chunks: list[RetrievedChunk] = []
        warnings: list[str] = []

        if intent == "simulation_what_if":
            params = self.simulator.parse_simulation_params(question)
            simulation = self.simulator.simulate(params)
            chunks = self.rag.retrieve(question, top_k=3)
        elif intent == "sql_analytics":
            sql_res, warn = self._run_text_to_sql(question, llm)
            if warn:
                warnings.append(warn)
            chunks = self.rag.retrieve(question, top_k=2)
        elif intent == "strategy_rag":
            chunks = self.rag.retrieve(question, top_k=5)
        else:  # hybrid
            sql_res, warn = self._run_text_to_sql(question, llm)
            if warn:
                warnings.append(warn)
            chunks = self.rag.retrieve(question, top_k=4)

        chart_spec = self._build_chart_spec(sql_res, simulation)

        # Synthesize final grounded response
        mode = llm.active_provider()
        model_name = "deterministic-copilot"
        answer = ""

        if mode != "builtin":
            context_blocks: list[str] = []
            if simulation:
                context_blocks.append(f"SIMULATOR OUTPUT:\n{json.dumps(simulation, indent=2)}")
            if sql_res and not sql_res.error:
                context_blocks.append(
                    f"SQL QUERY EXECUTED:\n{sql_res.sql}\n\nSQL ROWS ({sql_res.row_count}):\n"
                    f"{json.dumps(sql_res.rows[:20], indent=2)}"
                )
            if chunks:
                rag_text = "\n\n".join(
                    f"[{c.chunk.source} | {c.chunk.section}]\n{c.chunk.content}" for c in chunks
                )
                context_blocks.append(f"KNOWLEDGE BASE EXCERPTS:\n{rag_text}")

            llm_resp = llm.generate(
                SYNTHESIS_SYSTEM_PROMPT,
                f"USER QUESTION: {question}\n\nGROUNDED CONTEXT:\n" + "\n\n---\n\n".join(context_blocks),
                temperature=0.15,
                max_tokens=900,
            )
            if not llm_resp.error and llm_resp.text:
                answer = llm_resp.text
                model_name = llm_resp.model
            else:
                if llm_resp.error:
                    warnings.append(llm_resp.error)
                mode = "builtin (fallback)"

        if not answer:
            answer = self._synthesize_offline_answer(question, intent, sql_res, chunks, simulation)

        latency_ms = int((time.perf_counter() - start) * 1000)
        return CopilotResponse(
            answer=answer,
            intent=intent,
            mode=mode,
            model=model_name,
            latency_ms=latency_ms,
            sql_query=sql_res.sql if sql_res else None,
            sql_columns=sql_res.columns if sql_res else [],
            sql_rows=sql_res.rows if sql_res else [],
            sql_error=sql_res.error if sql_res else None,
            citations=[c.to_dict() for c in chunks],
            simulation=simulation,
            chart_spec=chart_spec,
            llm_warning="; ".join(warnings) if warnings else None,
        )
