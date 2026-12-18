"""End-to-end tests for SQL guardrails, RAG retrieval, What-If Simulator, Copilot, and API."""

from __future__ import annotations

from starlette.testclient import TestClient

from app import app
from src.copilot import SupplierCopilot
from src.database import ProcurementDatabase
from src.rag_engine import ProcurementRAG
from src.simulator import SimulationParams, SourcingSimulator


def test_sql_guardrails_block_destructive_queries() -> None:
    db = ProcurementDatabase()
    for bad_sql in [
        "DROP TABLE fact_purchase_orders;",
        "DELETE FROM dim_suppliers WHERE supplier_id = 'SUP-001'",
        "SELECT * FROM dim_suppliers; DROP TABLE dim_suppliers;",
        "PRAGMA table_info(dim_suppliers)",
    ]:
        res = db.execute_sql(bad_sql)
        assert res.error is not None, f"Expected error for unsafe SQL: {bad_sql}"


def test_sql_live_po_count_and_kestrel_tco() -> None:
    db = ProcurementDatabase()
    res = db.execute_sql("SELECT COUNT(*) AS cnt FROM fact_purchase_orders")
    assert res.error is None
    assert res.rows[0]["cnt"] == 1450

    kestrel = db.execute_sql(
        "SELECT ROUND(SUM(total_po_tco) / SUM(delivered_qty), 2) AS tco "
        "FROM fact_purchase_orders WHERE supplier_id = 'SUP-004'"
    )
    assert kestrel.error is None
    assert 43.0 <= kestrel.rows[0]["tco"] <= 44.0


def test_rag_retrieves_relevant_memo_sections() -> None:
    rag = ProcurementRAG()
    assert len(rag.chunks) > 15
    hits = rag.retrieve("Why was Kestrel rejected despite $37.90 FOB price?", top_k=3)
    assert hits
    combined = " ".join(h.chunk.content.lower() for h in hits)
    assert "kestrel" in combined
    assert "section 301" in combined or "tariff" in combined


def test_simulator_strategy_d_and_surge_breach() -> None:
    sim = SourcingSimulator()
    res_d = sim.simulate(SimulationParams(allocations={"SUP-003": 0.70, "SUP-001": 0.30}))
    assert abs(res_d["summary"]["total_enterprise_cost_m"] - 537.04) < 0.2
    assert abs(res_d["summary"]["net_savings_vs_incumbent_m"] - 23.38) < 0.2
    assert res_d["summary"]["capacity_breached"] is False

    res_surge = sim.simulate(
        SimulationParams(allocations={"SUP-004": 1.0}, annual_demand_units=15_000_000)
    )
    assert res_surge["summary"]["capacity_breached"] is True


def test_copilot_all_intents() -> None:
    copilot = SupplierCopilot()

    r_sql = copilot.ask("Which supplier wasted the most on expedited air freight?")
    assert r_sql.sql_query is not None
    assert len(r_sql.sql_rows) == 6

    r_rag = copilot.ask("What is the Q1-FY2027 implementation roadmap?")
    assert len(r_rag.citations) >= 1

    r_sim = copilot.ask("Simulate 60% Vanguard, 25% Apex, 15% Solaria at 14M demand with 15% China tariff hike")
    assert r_sim.intent == "simulation_what_if"
    assert r_sim.simulation is not None
    assert r_sim.chart_spec is not None


def test_api_endpoints() -> None:
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    ov = client.get("/api/overview")
    assert ov.status_code == 200
    assert ov.json()["kpis"]["total_pos"] == 1450

    chat = client.post("/api/chat", json={"question": "Compare all 5 sourcing strategies"})
    assert chat.status_code == 200
    assert "Strategy D" in chat.json()["answer"]

    sim = client.post("/api/simulate", json={"allocations": {"SUP-003": 0.7, "SUP-001": 0.3}})
    assert sim.status_code == 200
    assert sim.json()["summary"]["blended_dppm"] > 0

    bad_sql = client.post("/api/sql", json={"sql": "DROP TABLE dim_suppliers"})
    assert bad_sql.status_code == 400
