"""Load and validate trade specs. Single source of truth for all build targets."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parent.parent
SPECS = ROOT / "specs"
TRADES = ("house_cleaning", "pressure_washing", "window_cleaning")


class SpecError(ValueError):
    pass


@dataclass(frozen=True)
class JobType:
    id: str
    label: str
    unit: str
    rate: float                 # resolved base rate r0 (units per person-hour)
    material_cost_per_unit: float
    setup_minutes: float


@dataclass(frozen=True)
class Option:
    id: str
    label: str
    factor: float


@dataclass(frozen=True)
class Modifier:
    id: str
    label: str
    applies_to: tuple[str, ...]
    options: tuple[Option, ...]

    def factor(self, option_id: str) -> float:
        for o in self.options:
            if o.id == option_id:
                return o.factor
        raise SpecError(f"modifier {self.id}: unknown option {option_id!r}")


@dataclass(frozen=True)
class Addon:
    id: str
    label: str
    minutes: float
    cost: float


@dataclass(frozen=True)
class Trade:
    trade: str
    label: str
    version: str
    mode: str                   # "test" or "release"
    job_types: tuple[JobType, ...]
    modifiers: tuple[Modifier, ...]
    addons: tuple[Addon, ...]
    quote_fields: tuple[str, ...]
    calculator_job_types: tuple[str, ...]
    calculator_modifiers: tuple[str, ...]

    def job(self, job_id: str) -> JobType:
        for j in self.job_types:
            if j.id == job_id:
                return j
        raise SpecError(f"{self.trade}: unknown job type {job_id!r}")

    def modifier(self, mod_id: str) -> Modifier:
        for m in self.modifiers:
            if m.id == mod_id:
                return m
        raise SpecError(f"{self.trade}: unknown modifier {mod_id!r}")

    def addon(self, addon_id: str) -> Addon:
        for a in self.addons:
            if a.id == addon_id:
                return a
        raise SpecError(f"{self.trade}: unknown addon {addon_id!r}")


def load_engine_params() -> dict:
    return yaml.safe_load((SPECS / "engine.yaml").read_text())


def _validate(raw: dict) -> None:
    schema = json.loads((SPECS / "schema.json").read_text())
    jsonschema.validate(raw, schema)
    job_ids = [j["id"] for j in raw["job_types"]]
    if len(set(job_ids)) != len(job_ids):
        raise SpecError(f"{raw['trade']}: duplicate job type ids")
    mod_ids = [m["id"] for m in raw["modifiers"]]
    if len(set(mod_ids)) != len(mod_ids):
        raise SpecError(f"{raw['trade']}: duplicate modifier ids")
    for m in raw["modifiers"]:
        for target in m["applies_to"]:
            if target not in job_ids:
                raise SpecError(f"{raw['trade']}: modifier {m['id']} applies to unknown {target!r}")
        if m["options"][0]["factor"] != 1.0:
            raise SpecError(f"{raw['trade']}: modifier {m['id']} first option must be the 1.0 baseline")
    for j in raw["calculator"]["job_types"]:
        if j not in job_ids:
            raise SpecError(f"{raw['trade']}: calculator lists unknown job type {j!r}")
    for m in raw["calculator"]["modifiers"]:
        if m not in mod_ids:
            raise SpecError(f"{raw['trade']}: calculator lists unknown modifier {m!r}")


def load_trade(trade: str, mode: str = "test") -> Trade:
    """mode="test" falls back to test_only values; mode="release" refuses any null value."""
    if mode not in ("test", "release"):
        raise ValueError(mode)
    raw = yaml.safe_load((SPECS / "trades" / f"{trade}.yaml").read_text())
    _validate(raw)

    def resolve(value, test_value, what):
        if value is not None:
            return float(value)
        if mode == "release":
            raise SpecError(f"{trade}: {what} has no reviewed value (release build blocked)")
        if test_value is None:
            raise SpecError(f"{trade}: {what} has neither a value nor a test_only value")
        return float(test_value)

    jobs = tuple(
        JobType(j["id"], j["label"], j["unit"],
                resolve(j["base_rate"], j.get("test_only_rate"), f"base_rate of {j['id']}"),
                float(j["material_cost_per_unit"]), float(j["setup_minutes"]))
        for j in raw["job_types"]
    )
    mods = tuple(
        Modifier(m["id"], m["label"], tuple(m["applies_to"]), tuple(
            Option(o["id"], o["label"],
                   resolve(o["factor"], o.get("test_only_factor"), f"factor {m['id']}.{o['id']}"))
            for o in m["options"]))
        for m in raw["modifiers"]
    )
    addons = tuple(Addon(a["id"], a["label"], float(a["minutes"]), float(a["cost"])) for a in raw["addons"])
    return Trade(raw["trade"], raw["label"], raw["version"], mode, jobs, mods, addons,
                 tuple(raw["quote_fields"]), tuple(raw["calculator"]["job_types"]),
                 tuple(raw["calculator"]["modifiers"]))
