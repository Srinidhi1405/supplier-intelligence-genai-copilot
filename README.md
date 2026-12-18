# Supplier Intelligence GenAI Copilot
### Agentic AI | Hybrid RAG | Text-to-SQL | What-If Simulation

<p align="center">
  <a href="https://supplier-intelligence-genai.onrender.com/">
    <strong>🚀 LIVE DEMO</strong>
  </a>
  &nbsp; | &nbsp;
  <a href="https://github.com/Srinidhi1405/supplier-intelligence-genai-copilot">
    <strong>💻 SOURCE CODE</strong>
  </a>
</p>

An enterprise-inspired **Generative AI Procurement and Supply Chain Decision Support System** that combines Agentic AI, Retrieval-Augmented Generation (RAG), Natural Language-to-SQL, and What-If Simulation to transform supplier data into actionable sourcing intelligence.

The application is built around a Global Sourcing & Supply Management (GSSM) dataset containing **1,450 purchase orders, 6 Tier-1 suppliers, and over $537M in annual procurement spend**.

Users can ask natural-language questions, investigate supplier performance, explore procurement KPIs, and simulate alternative sourcing strategies through an interactive dashboard.

---

## 🌐 Live Application

**Try the application:** https://supplier-intelligence-genai.onrender.com/

The deployed application provides three primary modules:

1. **AI Copilot Chat** – Ask natural-language questions about suppliers, procurement costs, sourcing strategies, and operational performance.
2. **What-If Sourcing Simulator** – Experiment with supplier allocation mixes and macroeconomic disruptions to evaluate sourcing decisions.
3. **SQL & Data Explorer** – Execute read-only SQL queries and explore procurement analytics.

---

## 📌 Project Highlights

| Component | Capabilities |
|---|---|
| Agentic AI Copilot | Intent detection and intelligent pipeline routing |
| Hybrid RAG | Context-aware retrieval with source citations |
| Text-to-SQL | Natural-language questions translated into read-only SQL |
| What-If Simulator | Dynamic supplier allocation and TCO stress testing |
| Procurement Analytics | Supplier KPIs, OTIF, DPPM, and cost analysis |
| Interactive Dashboard | Dark-mode interface with dynamic Chart.js visualizations |
| REST API | Starlette-based API endpoints |
| Testing | Automated validation of core application components |

---

## 🏗️ System Architecture

The application follows a modular architecture with an Agentic Copilot Orchestrator coordinating multiple analytical pipelines.

### 1. Agentic Copilot Orchestrator

**File:** `src/copilot.py`

Routes user queries across four execution pipelines:

- `sql_analytics` – Structured procurement analytics.
- `simulation_what_if` – Scenario-based sourcing analysis.
- `strategy_rag` – Retrieval of sourcing strategies and domain knowledge.
- `hybrid` – Combines structured SQL analysis and contextual RAG retrieval.

The orchestrator synthesizes grounded responses, provides source citations, and generates Chart.js visualization specifications.

### 2. Read-Only Text-to-SQL Engine

**File:** `src/database.py`

Converts natural-language procurement questions into SQL queries.

Works with the following analytical tables:

- `dim_suppliers`
- `fact_purchase_orders`
- `supplier_scorecard`
- `sourcing_allocation_strategies`
- `scenario_simulation_results`
- `supplier_kpi_summary`

**Safety mechanism:** Enforces read-only SQL execution using `SELECT` and `WITH` query guardrails, preventing data modification operations.

### 3. Hybrid RAG Retrieval Engine

**File:** `src/rag_engine.py`

Retrieves relevant information from structured and unstructured procurement knowledge sources.

Knowledge sources include:

- Executive sourcing memo.
- Project overview documentation.
- Procurement KPI SQL definitions.
- Supplier scorecards.
- Sourcing allocation strategies.
- Scenario simulation fact sheets.

Uses TF-IDF retrieval with entity-aware boosting to improve contextual relevance and provide source-grounded responses.

### 4. What-If TCO & Stress-Test Simulator

**File:** `src/simulator.py`

Evaluates alternative supplier allocation strategies under changing operational and macroeconomic conditions.

Key parameters:

- Annual demand.
- Supplier allocation percentages.
- Freight cost multipliers.
- China tariff increases.
- Lead-time delays.
- Defect-rate multipliers.

Key outputs:

- Blended Quoted FOB.
- Landed Total Cost of Ownership (TCO).
- Net Savings vs. Incumbent.
- DPPM (Defective Parts Per Million).
- OTIF (On-Time In-Full).
- Supplier Risk Index.
- Capacity utilization and breach alerts.

The simulator identifies capacity utilization thresholds exceeding 85% and 100%.

### 5. Interactive Dashboard & REST API

**Files:** `app.py`, `static/index.html`

The frontend provides an interactive procurement intelligence dashboard featuring:

- AI Copilot Chat.
- What-If Sourcing Simulator.
- Read-Only SQL Explorer.
- Dynamic charts and analytical outputs.
- SQL execution traces and RAG source citations.

---

## 🛠️ Technology Stack

| Category | Technologies |
|---|---|
| Programming Language | Python |
| Backend Framework | Starlette |
| ASGI Server | Uvicorn |
| Generative AI | Google Gemini, OpenAI-compatible APIs, Ollama |
| AI Architecture | Agentic AI, Hybrid RAG, Text-to-SQL |
| Retrieval | TF-IDF, Entity-Aware Retrieval |
| Database | SQLite |
| Query Language | SQL |
| Frontend | HTML, CSS, JavaScript |
| Visualization | Chart.js |
| API Architecture | REST API |
| Testing | Pytest |
| Deployment | Render |
| Containerization | Docker |

---

## 📂 Project Structure

```text
supplier-intelligence-genai-copilot/
│
├── app.py
│
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── copilot.py
│   ├── database.py
│   ├── llm_client.py
│   ├── rag_engine.py
│   └── simulator.py
│
├── static/
│   └── index.html
│
├── data/
│   ├── purchase_orders.csv
│   ├── suppliers.csv
│   ├── supplier_scorecard.csv
│   ├── supplier_kpi_summary.csv
│   ├── sourcing_allocation_strategies.csv
│   ├── scenario_simulation_results.csv
│   └── scenarios_definition.csv
│
├── knowledge_base/
│   ├── EXECUTIVE_SOURCING_MEMO.md
│   └── PROJECT