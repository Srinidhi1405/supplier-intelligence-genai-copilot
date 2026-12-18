"""Starlette ASGI backend for the GSSM Supplier Intelligence GenAI Copilot."""

from __future__ import annotations

import os
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

from src.config import LLMConfig, STATIC_DIR
from src.copilot import SupplierCopilot
from src.simulator import SimulationParams

copilot = SupplierCopilot()


def _build_llm_override(payload: dict[str, Any]) -> LLMConfig | None:
    provider = str(payload.get("llm_provider", "")).strip().lower()
    api_key = str(payload.get("api_key", "")).strip()
    base_url = str(payload.get("base_url", "")).strip()
    model = str(payload.get("model", "")).strip()

    if not any([provider, api_key, base_url, model]):
        return None

    defaults = LLMConfig()
    effective_provider = provider or defaults.provider
    return LLMConfig(
        provider=effective_provider,
        gemini_api_key=api_key if effective_provider == "gemini" else defaults.gemini_api_key,
        gemini_model=model if (effective_provider == "gemini" and model) else defaults.gemini_model,
        openai_api_key=api_key if effective_provider == "openai" else defaults.openai_api_key,
        openai_base_url=base_url if (effective_provider == "openai" and base_url) else defaults.openai_base_url,
        openai_model=model if (effective_provider == "openai" and model) else defaults.openai_model,
        ollama_base_url=base_url if (effective_provider == "ollama" and base_url) else defaults.ollama_base_url,
        ollama_model=model if (effective_provider == "ollama" and model) else defaults.ollama_model,
    )


async def homepage(_request: Request) -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


async def health(_request: Request) -> JSONResponse:
    cfg = LLMConfig()
    return JSONResponse(
        {
            "status": "ok",
            "active_provider": cfg.resolve_active_provider(),
            "rag_chunks": len(copilot.rag.chunks),
        }
    )


async def overview(_request: Request) -> JSONResponse:
    return JSONResponse(copilot.db.get_overview())


async def chat_endpoint(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

    question = str(payload.get("question", "")).strip()
    if not question:
        return JSONResponse({"error": "Question must not be empty."}, status_code=400)

    llm_override = _build_llm_override(payload)
    result = copilot.ask(question, llm_override=llm_override)
    return JSONResponse(result.to_dict())


async def simulate_endpoint(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
        allocations = payload.get("allocations", {"SUP-003": 0.70, "SUP-001": 0.30})
        params = SimulationParams(
            allocations={str(k): float(v) for k, v in allocations.items()},
            annual_demand_units=int(payload.get("annual_demand_units", 12_000_000)),
            freight_multiplier=float(payload.get("freight_multiplier", 1.0)),
            china_tariff_hike_pct=float(payload.get("china_tariff_hike_pct", 0.0)),
            lead_time_delay_days=float(payload.get("lead_time_delay_days", 0.0)),
            defect_multiplier=float(payload.get("defect_multiplier", 1.0)),
        )
        result = copilot.simulator.simulate(params)
        return JSONResponse(result)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def sql_endpoint(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

    raw_sql = str(payload.get("sql", "")).strip()
    res = copilot.db.execute_sql(raw_sql)
    status = 400 if res.error else 200
    return JSONResponse(
        {
            "sql": res.sql,
            "columns": res.columns,
            "rows": res.rows,
            "row_count": res.row_count,
            "error": res.error,
        },
        status_code=status,
    )


routes = [
    Route("/", homepage, methods=["GET"]),
    Route("/api/health", health, methods=["GET"]),
    Route("/api/overview", overview, methods=["GET"]),
    Route("/api/chat", chat_endpoint, methods=["POST"]),
    Route("/api/simulate", simulate_endpoint, methods=["POST"]),
    Route("/api/sql", sql_endpoint, methods=["POST"]),
]

app = Starlette(debug=False, routes=routes)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
