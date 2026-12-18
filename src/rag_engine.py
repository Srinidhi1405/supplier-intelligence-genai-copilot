"""Hybrid TF-IDF + Entity-Boosted RAG engine over GSSM sourcing documents, SQL KPIs, and model tables."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.config import DATA_DIR, KB_DIR, SQL_DIR

ENTITY_KEYWORDS = (
    "kestrel",
    "vanguard",
    "apex",
    "lumina",
    "solaria",
    "zenith",
    "strategy a",
    "strategy b",
    "strategy c",
    "strategy d",
    "strategy e",
    "tariff",
    "section 301",
    "dppm",
    "otif",
    "tco",
    "expedite",
    "scrap",
    "holding",
    "surge",
    "bottleneck",
    "china+1",
    "vietnam",
    "taiwan",
    "korea",
    "roadmap",
    "tooling",
    "nre",
    "scorecard",
)


@dataclass(frozen=True)
class KnowledgeChunk:
    """Single retrievable document or structured fact chunk with source citation."""

    chunk_id: str
    source: str
    section: str
    content: str


@dataclass(frozen=True)
class RetrievedChunk:
    """Retrieved chunk paired with normalized similarity score."""

    chunk: KnowledgeChunk
    score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk.chunk_id,
            "source": self.chunk.source,
            "section": self.chunk.section,
            "score": round(self.score, 4),
            "content": self.chunk.content,
        }


class ProcurementRAG:
    """In-memory semantic/lexical RAG retriever over the Supplier Intelligence knowledge base."""

    def __init__(
        self,
        kb_dir: Path = KB_DIR,
        data_dir: Path = DATA_DIR,
        sql_dir: Path = SQL_DIR,
    ) -> None:
        self.kb_dir = kb_dir
        self.data_dir = data_dir
        self.sql_dir = sql_dir
        self.chunks: list[KnowledgeChunk] = []
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            stop_words="english",
            lowercase=True,
        )
        self._matrix = None
        self._build_index()

    def _chunk_markdown(self, file_path: Path) -> list[KnowledgeChunk]:
        if not file_path.exists():
            return []
        text = file_path.read_text(encoding="utf-8")
        sections = re.split(r"(?=^#{1,3}\s+)", text, flags=re.MULTILINE)
        chunks: list[KnowledgeChunk] = []
        for idx, block in enumerate(sections):
            cleaned = block.strip()
            if len(cleaned) < 40:
                continue
            first_line = cleaned.splitlines()[0].lstrip("# ").strip()
            chunks.append(
                KnowledgeChunk(
                    chunk_id=f"{file_path.stem}-{idx}",
                    source=file_path.name,
                    section=first_line[:90],
                    content=cleaned,
                )
            )
        return chunks

    def _chunk_sql_kpis(self, sql_path: Path) -> list[KnowledgeChunk]:
        if not sql_path.exists():
            return []
        text = sql_path.read_text(encoding="utf-8")
        blocks = re.split(r"(?=-- QUERY \d+:)", text)
        chunks: list[KnowledgeChunk] = []
        for idx, block in enumerate(blocks):
            cleaned = block.strip()
            if "-- QUERY" not in cleaned:
                continue
            header_match = re.search(r"-- (QUERY \d+:[^\n]+)", cleaned)
            section = header_match.group(1).strip() if header_match else f"SQL KPI {idx}"
            chunks.append(
                KnowledgeChunk(
                    chunk_id=f"sql-kpi-{idx}",
                    source=sql_path.name,
                    section=section,
                    content=cleaned,
                )
            )
        return chunks

    def _build_structured_fact_chunks(self) -> list[KnowledgeChunk]:
        chunks: list[KnowledgeChunk] = []

        strat_path = self.data_dir / "sourcing_allocation_strategies.csv"
        if strat_path.exists():
            df = pd.read_csv(strat_path)
            for idx, row in df.iterrows():
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=f"strategy-{idx}",
                        source="sourcing_allocation_strategies.csv",
                        section=str(row["strategy_name"]),
                        content=(
                            f"{row['strategy_name']}: {row['description']} "
                            f"Allocation: {row['supplier_allocation']}. "
                            f"Blended Quoted FOB: ${row['blended_quoted_price']:.2f}/unit, "
                            f"Blended Landed TCO: ${row['blended_tco_per_unit']:.2f}/unit "
                            f"(Hidden TCO Premium: +${row['hidden_tco_premium']:.2f}/unit). "
                            f"Blended DPPM: {row['blended_dppm']}, Blended OTIF: {row['blended_otd_pct']}%. "
                            f"Procurement Spend: ${row['procurement_spend_m']}M, "
                            f"Tooling NRE: ${row['tooling_nre_spend_m']}M, "
                            f"Total Enterprise Cost: ${row['total_enterprise_cost_m']}M, "
                            f"Net Savings vs Incumbent: +${row['net_savings_vs_incumbent_m']}M, "
                            f"Sourcing Risk Index: {row['risk_index']}/100."
                        ),
                    )
                )

        score_path = self.data_dir / "supplier_scorecard.csv"
        if score_path.exists():
            df = pd.read_csv(score_path)
            for idx, row in df.iterrows():
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=f"scorecard-{idx}",
                        source="supplier_scorecard.csv",
                        section=f"Rank #{row['rank']} - {row['supplier_name']} ({row['country']})",
                        content=(
                            f"Supplier {row['supplier_name']} ({row['supplier_id']}, {row['country']}) ranks #{row['rank']} "
                            f"with Composite Sourcing Score {row['composite_sourcing_score']}/100. "
                            f"Quoted Price: ${row['quoted_price']:.2f}, Landed TCO: ${row['effective_tco']:.2f} "
                            f"(Hidden Cost Delta: +${row['hidden_tco_cost']:.2f}). "
                            f"Defect Rate: {row['defect_dppm']} DPPM, OTIF: {row['otd_pct']}%, "
                            f"Monthly Capacity: {int(row['monthly_capacity']):,} units ({int(row['annual_capacity']):,}/yr). "
                            f"Sub-scores -> Cost: {row['score_cost']}, Quality: {row['score_quality']}, "
                            f"Delivery: {row['score_delivery']}, Capacity: {row['score_capacity']}, "
                            f"Geopolitical/ESG: {row['score_geopolitical_esg']}."
                        ),
                    )
                )

        scn_def_path = self.data_dir / "scenarios_definition.csv"
        scn_res_path = self.data_dir / "scenario_simulation_results.csv"
        if scn_def_path.exists() and scn_res_path.exists():
            defs = pd.read_csv(scn_def_path)
            res = pd.read_csv(scn_res_path)
            for _, drow in defs.iterrows():
                sid = drow["scenario_id"]
                sub = res[res["scenario_id"] == sid]
                lines = [
                    f"Scenario {sid} - {drow['scenario_name']}: {drow['description']} "
                    f"(Volume x{drow['volume_multiplier']}, Freight x{drow['freight_cost_multiplier']}, "
                    f"Tariff Hike +{drow['tariff_hike_pct']}%, Lead Time +{drow['lead_time_expansion_days']}d)."
                ]
                for _, r in sub.iterrows():
                    breach = "CAPACITY BREACHED" if r["capacity_breached"] else "Within Cap"
                    lines.append(
                        f"- {r['supplier_name']} ({r['country']}): Unit TCO ${r['scenario_unit_tco']:.2f}, "
                        f"Total Spend ${r['total_spend_millions']:.2f}M, "
                        f"Utilization {r['capacity_utilization_pct']}% ({breach})."
                    )
                chunks.append(
                    KnowledgeChunk(
                        chunk_id=f"scenario-{sid}",
                        source="scenario_simulation_results.csv",
                        section=f"{sid}: {drow['scenario_name']}",
                        content="\n".join(lines),
                    )
                )

        return chunks

    def _build_index(self) -> None:
        all_chunks: list[KnowledgeChunk] = []
        for md_file in sorted(self.kb_dir.glob("*.md")):
            all_chunks.extend(self._chunk_markdown(md_file))
        all_chunks.extend(self._chunk_sql_kpis(self.sql_dir / "procurement_kpis.sql"))
        all_chunks.extend(self._build_structured_fact_chunks())

        self.chunks = all_chunks
        corpus = [f"{c.section}\n{c.content}" for c in self.chunks]
        self._matrix = self.vectorizer.fit_transform(corpus) if corpus else None

    def retrieve(self, query: str, top_k: int = 5) -> list[RetrievedChunk]:
        """Return top-k most relevant knowledge chunks using TF-IDF cosine + entity overlap boost."""
        if not self.chunks or self._matrix is None:
            return []

        q_vec = self.vectorizer.transform([query])
        sims = cosine_similarity(q_vec, self._matrix).flatten()

        q_lower = query.lower()
        active_entities = [kw for kw in ENTITY_KEYWORDS if kw in q_lower]

        boosted_scores = np.copy(sims)
        for idx, chunk in enumerate(self.chunks):
            haystack = f"{chunk.section} {chunk.content}".lower()
            entity_hits = sum(1 for kw in active_entities if kw in haystack)
            if entity_hits:
                boosted_scores[idx] += 0.12 * entity_hits
            if chunk.source == "EXECUTIVE_SOURCING_MEMO.md":
                boosted_scores[idx] += 0.02

        top_indices = np.argsort(boosted_scores)[::-1][:top_k]
        results: list[RetrievedChunk] = []
        for idx in top_indices:
            score = float(boosted_scores[idx])
            if score > 0.03:
                results.append(RetrievedChunk(chunk=self.chunks[int(idx)], score=score))
        return results
