"""Interactive What-If Sourcing Allocation & Stress-Test TCO Simulator."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import DATA_DIR

TOOLING_NRE_PER_SUPPLIER_USD = 3_500_000.0
WACC_ANNUAL = 0.20

SUPPLIER_ALIASES: dict[str, str] = {
    "apex": "SUP-001",
    "sup-001": "SUP-001",
    "korea": "SUP-001",
    "lumina": "SUP-002",
    "sup-002": "SUP-002",
    "japan": "SUP-002",
    "vanguard": "SUP-003",
    "sup-003": "SUP-003",
    "taiwan": "SUP-003",
    "kestrel": "SUP-004",
    "sup-004": "SUP-004",
    "china": "SUP-004",
    "solaria": "SUP-005",
    "sup-005": "SUP-005",
    "vietnam": "SUP-005",
    "zenith": "SUP-006",
    "sup-006": "SUP-006",
    "malaysia": "SUP-006",
}


@dataclass
class SimulationParams:
    """Parameters defining a custom sourcing allocation and macro stress-test."""

    allocations: dict[str, float]
    annual_demand_units: int = 12_000_000
    freight_multiplier: float = 1.0
    china_tariff_hike_pct: float = 0.0
    lead_time_delay_days: float = 0.0
    defect_multiplier: float = 1.0


class SourcingSimulator:
    """Reproduces and generalizes the GSSM TCO & Risk optimization engine for live what-if queries."""

    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.suppliers = pd.read_csv(data_dir / "suppliers.csv")
        self.pos = pd.read_csv(data_dir / "purchase_orders.csv")
        self.empirical = self._compute_empirical_metrics()

    def _compute_empirical_metrics(self) -> dict[str, dict[str, float]]:
        metrics: dict[str, dict[str, float]] = {}
        for sup_id, group in self.pos.groupby("supplier_id"):
            delivered = float(group["delivered_qty"].sum())
            defects = float(group["defect_qty"].sum())
            metrics[str(sup_id)] = {
                "avg_lead_time": float(group["lead_time_days"].mean()),
                "otd_pct": float((group["on_time_in_full"].sum() / len(group)) * 100.0),
                "empirical_dppm": float((defects / delivered) * 1_000_000.0) if delivered else 0.0,
                "unit_quoted": float(group["unit_quoted_price"].mean()),
                "unit_freight": float(group["total_freight_cost"].sum() / delivered),
                "unit_tariff": float(group["tariff_duty_cost"].sum() / delivered),
                "unit_inspection": float(group["inspection_cost"].sum() / delivered),
                "unit_scrap": float(group["defect_scrap_cost"].sum() / delivered),
                "unit_holding": float(group["inventory_holding_cost"].sum() / delivered),
                "unit_tco": float(group["total_po_tco"].sum() / delivered),
            }
        return metrics

    def _supplier_shocked_unit_tco(
        self,
        sup_row: pd.Series,
        emp: dict[str, float],
        params: SimulationParams,
    ) -> dict[str, float]:
        unit_quote = float(sup_row["quoted_unit_cost"])
        is_baseline = (
            abs(params.freight_multiplier - 1.0) < 1e-6
            and abs(params.china_tariff_hike_pct) < 1e-6
            and abs(params.lead_time_delay_days) < 1e-6
            and abs(params.defect_multiplier - 1.0) < 1e-6
        )
        if is_baseline:
            return {
                "quoted_fob": round(unit_quote, 2),
                "freight": round(emp["unit_freight"], 2),
                "tariff": round(emp["unit_tariff"], 2),
                "inspection": round(emp["unit_inspection"], 2),
                "scrap": round(emp["unit_scrap"], 2),
                "holding": round(emp["unit_holding"], 2),
                "unit_tco": round(emp["unit_tco"], 2),
            }

        unit_freight = emp["unit_freight"] * params.freight_multiplier
        if params.lead_time_delay_days >= 10:
            unit_freight += ((100.0 - emp["otd_pct"]) / 100.0) * 2.5

        tariff_pct = float(sup_row["tariff_rate_pct"]) + (
            params.china_tariff_hike_pct if sup_row["country"] == "China" else 0.0
        )
        unit_tariff = unit_quote * (tariff_pct / 100.0)
        unit_inspection = emp["unit_inspection"]
        unit_scrap = emp["unit_scrap"] * params.defect_multiplier
        expanded_lead = emp["avg_lead_time"] + params.lead_time_delay_days
        unit_holding = unit_quote * (WACC_ANNUAL / 365.0) * (expanded_lead + 14.0)
        unit_tco = unit_quote + unit_freight + unit_tariff + unit_inspection + unit_scrap + unit_holding

        return {
            "quoted_fob": round(unit_quote, 2),
            "freight": round(unit_freight, 2),
            "tariff": round(unit_tariff, 2),
            "inspection": round(unit_inspection, 2),
            "scrap": round(unit_scrap, 2),
            "holding": round(unit_holding, 2),
            "unit_tco": round(unit_tco, 2),
        }

    def simulate(self, params: SimulationParams) -> dict[str, Any]:
        """Compute blended TCO, spend, savings vs incumbent, capacity stress, and risk index."""
        cleaned = {k: float(v) for k, v in params.allocations.items() if float(v) > 0}
        if not cleaned:
            cleaned = {"SUP-003": 0.70, "SUP-001": 0.30}

        total_weight = sum(cleaned.values())
        normalized = {k: v / total_weight for k, v in cleaned.items()}

        blended_quoted = 0.0
        blended_tco = 0.0
        blended_dppm = 0.0
        blended_otd = 0.0
        procurement_spend_usd = 0.0
        supplier_breakdown: list[dict[str, Any]] = []

        for sup_id, share in normalized.items():
            match = self.suppliers[self.suppliers["supplier_id"] == sup_id]
            if match.empty:
                raise ValueError(f"Unknown supplier_id: {sup_id}")
            sup_row = match.iloc[0]
            emp = self.empirical[sup_id]
            costs = self._supplier_shocked_unit_tco(sup_row, emp, params)

            allocated_units = params.annual_demand_units * share
            annual_capacity = int(sup_row["monthly_capacity_units"]) * 12
            utilization_pct = (allocated_units / annual_capacity) * 100.0
            supplier_spend_m = (costs["unit_tco"] * allocated_units) / 1_000_000.0

            blended_quoted += costs["quoted_fob"] * share
            blended_tco += costs["unit_tco"] * share
            blended_dppm += (emp["empirical_dppm"] * params.defect_multiplier) * share
            blended_otd += emp["otd_pct"] * share
            procurement_spend_usd += costs["unit_tco"] * allocated_units

            cap_status = "OPTIMAL"
            if utilization_pct > 100.0:
                cap_status = "CRITICAL DEFICIT"
            elif utilization_pct > 85.0:
                cap_status = "WARNING (>85%)"

            supplier_breakdown.append(
                {
                    "supplier_id": sup_id,
                    "supplier_name": str(sup_row["supplier_name"]),
                    "country": str(sup_row["country"]),
                    "share_pct": round(share * 100.0, 1),
                    "allocated_units": int(round(allocated_units)),
                    "annual_capacity": annual_capacity,
                    "capacity_utilization_pct": round(utilization_pct, 1),
                    "capacity_status": cap_status,
                    "quoted_fob": costs["quoted_fob"],
                    "unit_tco": costs["unit_tco"],
                    "unit_tariff": costs["tariff"],
                    "unit_freight": costs["freight"],
                    "unit_scrap": costs["scrap"],
                    "unit_holding": costs["holding"],
                    "spend_m": round(supplier_spend_m, 2),
                }
            )

        tooling_nre_m = (len(normalized) * TOOLING_NRE_PER_SUPPLIER_USD) / 1_000_000.0
        procurement_spend_m = procurement_spend_usd / 1_000_000.0
        total_enterprise_cost_m = procurement_spend_m + tooling_nre_m

        # Dynamic Strategy B (100% Apex) benchmark under the exact same macro parameters
        apex_row = self.suppliers[self.suppliers["supplier_id"] == "SUP-001"].iloc[0]
        apex_tco = self._supplier_shocked_unit_tco(apex_row, self.empirical["SUP-001"], params)["unit_tco"]
        incumbent_baseline_m = ((apex_tco * params.annual_demand_units) + TOOLING_NRE_PER_SUPPLIER_USD) / 1_000_000.0
        net_savings_m = incumbent_baseline_m - total_enterprise_cost_m

        single_source_risk = 25.0 if len(normalized) == 1 else 0.0
        dppm_risk = (blended_dppm / 4800.0) * 40.0
        otd_risk = ((100.0 - blended_otd) / 20.0) * 35.0
        capacity_penalty = sum(
            12.0 for item in supplier_breakdown if item["capacity_utilization_pct"] > 100.0
        )
        risk_index = round(min(100.0, single_source_risk + dppm_risk + otd_risk + capacity_penalty), 1)

        return {
            "inputs": {
                "allocations_pct": {k: round(v * 100.0, 1) for k, v in normalized.items()},
                "annual_demand_units": params.annual_demand_units,
                "freight_multiplier": params.freight_multiplier,
                "china_tariff_hike_pct": params.china_tariff_hike_pct,
                "lead_time_delay_days": params.lead_time_delay_days,
                "defect_multiplier": params.defect_multiplier,
            },
            "summary": {
                "blended_quoted_fob": round(blended_quoted, 2),
                "blended_landed_tco": round(blended_tco, 2),
                "hidden_tco_premium": round(blended_tco - blended_quoted, 2),
                "blended_dppm": int(round(blended_dppm)),
                "blended_otd_pct": round(blended_otd, 1),
                "procurement_spend_m": round(procurement_spend_m, 2),
                "tooling_nre_m": round(tooling_nre_m, 2),
                "total_enterprise_cost_m": round(total_enterprise_cost_m, 2),
                "incumbent_baseline_m": round(incumbent_baseline_m, 2),
                "net_savings_vs_incumbent_m": round(net_savings_m, 2),
                "risk_index": risk_index,
                "capacity_breached": any(s["capacity_utilization_pct"] > 100.0 for s in supplier_breakdown),
            },
            "suppliers": sorted(supplier_breakdown, key=lambda x: x["share_pct"], reverse=True),
        }

    @staticmethod
    def parse_simulation_params(question: str) -> SimulationParams:
        """Extract custom supplier splits and macro stress parameters from natural language."""
        q = question.lower()
        allocations: dict[str, float] = {}

        # Match patterns like "60% vanguard", "vanguard 60%", "70% taiwan"
        for alias, sup_id in SUPPLIER_ALIASES.items():
            p1 = re.search(rf"(\d+(?:\.\d+)?)\s*%\s*(?:to|for|with|on)?\s*{re.escape(alias)}\b", q)
            p2 = re.search(rf"\b{re.escape(alias)}\s*(?:at|to|:)?\s*(\d+(?:\.\d+)?)\s*%", q)
            if p1:
                allocations[sup_id] = allocations.get(sup_id, 0.0) + float(p1.group(1))
            elif p2:
                allocations[sup_id] = allocations.get(sup_id, 0.0) + float(p2.group(1))

        if not allocations:
            if "kestrel" in q or "china" in q and "china+1" not in q:
                allocations = {"SUP-004": 1.0}
            elif "strategy e" in q or "china+1" in q or "solaria" in q or "vietnam" in q:
                allocations = {"SUP-003": 0.65, "SUP-005": 0.35}
            elif "strategy c" in q or "3-way" in q or "three-way" in q:
                allocations = {"SUP-001": 0.33, "SUP-002": 0.33, "SUP-003": 0.34}
            elif "strategy b" in q or "incumbent" in q or ("apex" in q and "vanguard" not in q):
                allocations = {"SUP-001": 1.0}
            else:
                allocations = {"SUP-003": 0.70, "SUP-001": 0.30}

        annual_demand = 12_000_000
        m_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|million)\s*(?:units|demand)?", q)
        if m_match:
            annual_demand = int(float(m_match.group(1)) * 1_000_000)
        elif "25%" in q and ("surge" in q or "demand" in q or "ramp" in q):
            annual_demand = 15_000_000

        tariff_hike = 0.0
        t_match = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:tariff|section 301|duty)", q)
        if t_match:
            val = float(t_match.group(1))
            tariff_hike = val - 7.5 if ("to " in q and val >= 15) else val
        elif "tariff" in q and ("hike" in q or "spike" in q):
            tariff_hike = 15.0

        freight_mult = 1.0
        f_match = re.search(r"(\d+(?:\.\d+)?)\s*x\s*freight", q)
        if f_match:
            freight_mult = float(f_match.group(1))
        elif "bottleneck" in q or "port congestion" in q:
            freight_mult = 2.2

        lead_delay = 0.0
        d_match = re.search(r"\+?(\d+)\s*day[s]?\s*(?:delay|lead|shipping)", q)
        if d_match:
            lead_delay = float(d_match.group(1))
        elif "bottleneck" in q or "port congestion" in q:
            lead_delay = 12.0

        return SimulationParams(
            allocations=allocations,
            annual_demand_units=annual_demand,
            freight_multiplier=freight_mult,
            china_tariff_hike_pct=tariff_hike,
            lead_time_delay_days=lead_delay,
        )
