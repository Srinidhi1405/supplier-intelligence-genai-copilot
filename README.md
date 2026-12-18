# Supplier Intelligence GenAI Copilot (RAG + Text-to-SQL + What-If Simulator)

An enterprise **GenAI Procurement & Supply Chain Copilot** built on top of the **Global Sourcing & Supply Management (GSSM) Supplier Intelligence** dataset (**1,450 Purchase Orders**, **6 Tier-1 OLED Display Suppliers**, **$537M+ Annual Spend**).

It answers natural-language executive questions over the dashboard's SQLite database (`procurement.db`), sourcing decision memo, SQL KPI definitions, and TCO optimization model—with **zero-config offline execution** out of the box and optional **Google Gemini / OpenAI-compatible / Ollama** LLM integration.

---

## Architecture

1. **Intent Router (`src/copilot.py`)**
   Routes questions across `sql_analytics`, `simulation_what_if`, `strategy_rag`, or `hybrid` pipelines.
2. **Read-Only Text-to-SQL Engine (`src/database.py`)**
   - Queries `dim_suppliers`, `fact_purchase_orders` (1,450 POs), `supplier_scorecard`, `sourcing_allocation_strategies`, `scenario_simulation_results`, and `supplier_kpi_summary`.
   - Enforces strict single-statement `SELECT`/`WITH` guardrails (blocks `DROP`, `DELETE`, `UPDATE`, `INSERT`, `PRAGMA`, etc.) and auto-repairs SQLite syntax errors in LLM mode.
3. **Hybrid RAG Retriever (`src/rag_engine.py`)**
   - Indexes `EXECUTIVE_SOURCING_MEMO.md`, `PROJECT_OVERVIEW.md`, `sql/procurement_kpis.sql`, and structured strategy/scorecard/scenario fact sheets using TF-IDF + entity-aware boosting with exact source citations.
4. **What-If TCO & Stress-Test Simulator (`src/simulator.py`)**
   - Simulates any custom supplier allocation mix under demand surges, freight multipliers, Section 301 tariff hikes, and lead-time delays, flagging >85% / >100% capacity breaches.
5. **Interactive Web UI & REST API (`app.py`, `static/index.html`)**
   - **AI Copilot Chat** with auto-generated Chart.js visuals and collapsible SQL/RAG execution traces.
   - **What-If Sourcing Simulator** with live supplier sliders and macro shock controls.
   - **Read-Only SQL Explorer** with preset GSSM KPI queries.

---

## Quick Start

```bash
cd supplier-intelligence-genai
python app.py
```

Open **http://127.0.0.1:8000** in your browser.

### Optional: Enable Generative LLM Mode
Copy `.env.example` to `.env` and set `GEMINI_API_KEY`, `OPENAI_API_KEY`, or `OLLAMA_BASE_URL`—or select the provider directly in the top-right UI bar.
