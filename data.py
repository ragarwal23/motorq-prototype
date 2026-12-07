"""Deterministic synthetic Texas rental network used by the demo and tests."""
from __future__ import annotations

import random

from models import Branch, BranchStock, CLASSES, Lane, Network

_BRANCHES = [
    ("Dallas", 32.78, -96.80), ("Fort Worth", 32.76, -97.33),
    ("Austin", 30.27, -97.74), ("San Antonio", 29.42, -98.49),
    ("Houston", 29.76, -95.37), ("Waco", 31.55, -97.15),
    ("El Paso", 31.76, -106.49),
]
_MILES = {"Dallas": {"Fort Worth": 35, "Austin": 200, "San Antonio": 275, "Houston": 240, "Waco": 100, "El Paso": 635},
          "Fort Worth": {"Austin": 190, "San Antonio": 270, "Houston": 260, "Waco": 90, "El Paso": 610},
          "Austin": {"San Antonio": 80, "Houston": 165, "Waco": 100, "El Paso": 575},
          "San Antonio": {"Houston": 200, "Waco": 180, "El Paso": 550},
          "Houston": {"Waco": 185, "El Paso": 745}, "Waco": {"El Paso": 625}}


def make_network(seed: int = 7) -> Network:
    """Return repeatable data; only demand carries small seeded forecast noise."""
    rng = random.Random(seed)
    names = [name for name, _, _ in _BRANCHES]
    miles = {name: {} for name in names}
    for a, row in _MILES.items():
        for b, distance in row.items():
            miles[a][b] = distance
            miles[b][a] = distance
    base = {"pickup": (12, 8), "moving_truck": (9, 6), "box_truck": (7, 5)}
    stock: list[BranchStock] = []
    for name in names:
        for cls in CLASSES:
            hand, demand = base[cls]
            # Tuned shortage/surplus pairs for each demo action type.
            if (name, cls) == ("Dallas", "moving_truck"): hand, demand = 25, 6
            if (name, cls) == ("Fort Worth", "moving_truck"): hand, demand = 2, 6
            if (name, cls) == ("Austin", "moving_truck"): hand, demand = 2, 8
            if (name, cls) == ("San Antonio", "pickup"): hand, demand = 35, 7
            if (name, cls) == ("Houston", "pickup"): hand, demand = 1, 11
            if (name, cls) == ("El Paso", "box_truck"): hand, demand = 1, 5
            if (name, cls) == ("Waco", "moving_truck"): hand, demand = 7, 6
            stock.append(BranchStock(branch=name, vehicle_class=cls, on_hand=hand,
                demand_per_day=round(demand * rng.uniform(.9, 1.1), 2)))
    lanes = [
        Lane(origin="Dallas", dest="Austin", vehicle_class="moving_truck", trips_per_day=6),
        Lane(origin="Austin", dest="Dallas", vehicle_class="moving_truck", trips_per_day=6),
        Lane(origin="San Antonio", dest="Houston", vehicle_class="pickup", trips_per_day=0),
        Lane(origin="Dallas", dest="Fort Worth", vehicle_class="moving_truck", trips_per_day=1),
        Lane(origin="Fort Worth", dest="Dallas", vehicle_class="moving_truck", trips_per_day=1),
    ]
    return Network(branches=[Branch(name=n, lat=lat, lon=lon) for n, lat, lon in _BRANCHES], miles=miles, stock=stock, lanes=lanes)
