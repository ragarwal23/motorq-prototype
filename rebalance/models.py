"""Validated inputs and result records for the fleet rebalancing prototype."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

VehicleClass = Literal["pickup", "moving_truck", "box_truck"]
CLASSES: tuple[VehicleClass, ...] = ("pickup", "moving_truck", "box_truck")


class Branch(BaseModel):
    name: str
    lat: float
    lon: float


class BranchStock(BaseModel):
    branch: str
    vehicle_class: VehicleClass
    on_hand: int = Field(ge=0)
    demand_per_day: float = Field(ge=0)


class Lane(BaseModel):
    origin: str
    dest: str
    vehicle_class: VehicleClass
    trips_per_day: float = Field(ge=0)


class Network(BaseModel):
    branches: list[Branch]
    miles: dict[str, dict[str, float]]
    stock: list[BranchStock]
    lanes: list[Lane]

    @model_validator(mode="after")
    def valid_network(self) -> "Network":
        names = {b.name for b in self.branches}
        if len(names) != len(self.branches):
            raise ValueError("branch names must be unique")
        for a, row in self.miles.items():
            if a not in names or set(row) != names - {a}:
                raise ValueError("miles must cover every other known branch")
            for b, distance in row.items():
                if distance < 0 or self.miles.get(b, {}).get(a) != distance:
                    raise ValueError("miles must be non-negative and symmetric")
        expected = {(branch, cls) for branch in names for cls in CLASSES}
        actual = {(s.branch, s.vehicle_class) for s in self.stock}
        if actual != expected or len(actual) != len(self.stock):
            raise ValueError("need one stock row per branch and vehicle class")
        for lane in self.lanes:
            if lane.origin not in names or lane.dest not in names or lane.origin == lane.dest:
                raise ValueError("lanes must connect distinct known branches")
        return self


class Settings(BaseModel):
    horizon: int = Field(default=7, ge=1)
    buffer: int = Field(default=1, ge=0)
    margin: dict[VehicleClass, float] = {"pickup": 45, "moving_truck": 75, "box_truck": 95}
    drive_per_mile: float = Field(default=1.8, ge=0)
    drive_days: int = Field(default=1, ge=0)
    haul_per_mile: float = Field(default=3.0, ge=0)
    haul_days: int = Field(default=2, ge=0)
    haul_capacity: dict[VehicleClass, int] = {"pickup": 4, "moving_truck": 2, "box_truck": 2}
    discount: float = Field(default=25, ge=0)
    response: float = Field(default=.30, ge=0, le=1)
    dropoff_fee: float = Field(default=50, ge=0)
    price_delay: int = Field(default=2, ge=0)
    price_range: float = Field(default=.50, ge=0, le=1)
    relocation_takers: float = Field(default=1, ge=0)
    relocation_incentive: float = Field(default=40, ge=0)
    relocation_max_miles: float = Field(default=300, ge=0)

    @model_validator(mode="after")
    def complete_settings(self) -> "Settings":
        if set(self.margin) != set(CLASSES) or set(self.haul_capacity) != set(CLASSES):
            raise ValueError("margin and haul_capacity need every vehicle class")
        if any(value < 0 for value in self.margin.values()):
            raise ValueError("margins must be non-negative")
        if any(value <= 0 for value in self.haul_capacity.values()):
            raise ValueError("haul capacities must be positive")
        return self


class Adjustment(BaseModel):
    """A dated change to the simulation: move trucks, scale a lane's demand, or add relocation riders."""
    kind: Literal["move", "scale", "extra"]
    origin: str
    dest: str
    amount: float
    from_day: int = 0
    arrive_day: int = 0


class SimResult(BaseModel):
    """One class simulated day by day: morning stock, served trips by lane and tier, served and lost days."""
    stock: dict[str, list[float]]
    trips: dict[str, dict[str, list[float]]]
    served: dict[str, float]
    lost: dict[str, float]


class Option(BaseModel):
    method: Literal["drive", "haul", "discount", "dropoff_fee", "relocation", "nothing"]
    donor: str
    receiver: str
    vehicle_class: VehicleClass
    miles: float = 0
    trucks: float = 0
    cost: float = 0
    gain: float = 0
    receiver_days: float = 0
    donor_days: float = 0
    other_days: float = 0
    net_value: float = 0
    low: float = 0
    high: float = 0
    feasible: bool = True
    note: str = ""
    donor_change: list[float] = []
    receiver_change: list[float] = []


Signoff = Literal["donor_branch", "revenue_mgmt", "fleet_ops"]


class Ledger(BaseModel):
    """Who gains and who loses from one option; parts sum to HQ net value."""
    hq_net: float
    hq_days: float
    receiver_value: float
    donor_value: float
    other_value: float
    donor_credit: float
    donor_score_with_credit: float
    rm_cash: float
    ops_cost: float
    signoffs: list[Signoff]


class Recommendation(BaseModel):
    """The agent's choice (or the engine's, on fallback). Text fields are number-free; code renders figures."""
    option_id: str
    source: Literal["ai", "engine"]
    why: str
    evidence_kind: Literal["none", "context", "flag"] = "none"
    evidence: str = ""
    assumption_conflicts: list[str] = []
    concerns: list[str] = []
    tool_calls: list[str] = []
    fallback_reason: str = ""


class Plan(BaseModel):
    actions: list[Option] = []
    gap_options: dict[str, list[Option]] = {}
    lost_days_before: float
    lost_days_after: float
    total_net_value: float
    total_cost: float
    paths_before: dict[str, list[float]]
    paths_after: dict[str, list[float]]


class BranchImpact(BaseModel):
    branch: str
    trucks_in: float
    trucks_out: float
    local_days_change: float
    local_value_change: float
    donor_credit: float
    scorecard_with_credit: float


class ValueBreakdown(BaseModel):
    """One option's net value as a plain sum: days x profit/day + other gain - cost."""
    days_recovered: float
    profit_per_day: float
    capacity_value: float
    other_gain: float
    cost: float
    net_value: float
    worth_doing: bool


class Shortage(BaseModel):
    """A branch/class that loses rental days before any action, and its best option."""
    branch: str
    vehicle_class: VehicleClass
    kind: Literal["steady drain", "one-off"]
    lost_days: float
    value_at_stake: float
    recommended: Option
