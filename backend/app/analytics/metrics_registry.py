"""Declarative governed metric registry loaded from config/metric_tree.yaml."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

CONFIG_ROOT = Path("config")
METRIC_TREE_PATH = CONFIG_ROOT / "metric_tree.yaml"
INDUSTRY_PACKS_DIR = CONFIG_ROOT / "industry_packs"


class MetricDefinition(BaseModel):
    metric_id: str
    display_name: str
    department_id: str
    formula_description: str
    numerator: str
    denominator: str
    grain: str
    date_basis: str
    test_type: Literal["yoy_robust_z", "two_proportion_z"]
    min_abs_delta: float = 0.0
    min_rel_delta: float = 0.0
    higher_is_better: bool = True
    typical_lag_days_to_mrr: int = 0


class LagEdge(BaseModel):
    from_metric: str
    to_metric: str
    lag_min_days: int
    lag_max_days: int
    description: str


class MetricRegistry(BaseModel):
    version: str
    currency: str = "BHD"
    gross_margin_assumption: float = 0.78
    min_sample_size: int = 20
    default_alpha: float = 0.01
    metrics: list[MetricDefinition]
    lag_edges: list[LagEdge] = Field(default_factory=list)

    def by_id(self, metric_id: str) -> MetricDefinition:
        for m in self.metrics:
            if m.metric_id == metric_id:
                return m
        raise KeyError(f"Unknown metric_id: {metric_id}")

    def for_department(self, department_id: str) -> list[MetricDefinition]:
        return [m for m in self.metrics if m.department_id == department_id]

    def metric_map(self) -> dict[str, MetricDefinition]:
        return {m.metric_id: m for m in self.metrics}


@lru_cache(maxsize=1)
def load_metric_registry(path: Path = METRIC_TREE_PATH) -> MetricRegistry:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return MetricRegistry.model_validate(raw)


def load_industry_packs(packs_dir: Path = INDUSTRY_PACKS_DIR) -> list[dict]:
    packs: list[dict] = []
    if not packs_dir.exists():
        return packs
    for yml_path in sorted(packs_dir.glob("*.yaml")):
        packs.append(yaml.safe_load(yml_path.read_text(encoding="utf-8")))
    return packs
