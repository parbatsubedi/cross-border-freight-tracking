"""Aggregations for the analytics dashboard and thesis evaluation."""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class GateEvent:
    shipment_id: uuid.UUID
    geofence_id: uuid.UUID
    geofence_name: str
    kind: str  # "enter" | "exit"
    occurred_at: datetime


@dataclass
class DwellStats:
    geofence_id: uuid.UUID
    geofence_name: str
    completed_visits: int
    in_progress: int
    mean_hours: float | None
    median_hours: float | None
    p90_hours: float | None
    max_hours: float | None
    durations_hours: list[float]


def _percentile(values: list[float], q: float) -> float:
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def customs_dwell_stats(events: list[GateEvent]) -> list[DwellStats]:
    """Pair each customs-yard entry with the next exit of the same shipment and yard."""
    per_key: dict[tuple, list[GateEvent]] = defaultdict(list)
    names: dict[uuid.UUID, str] = {}
    for e in events:
        per_key[(e.geofence_id, e.shipment_id)].append(e)
        names[e.geofence_id] = e.geofence_name

    durations: dict[uuid.UUID, list[float]] = defaultdict(list)
    open_visits: dict[uuid.UUID, int] = defaultdict(int)
    for (gid, _sid), evs in per_key.items():
        evs.sort(key=lambda e: e.occurred_at)
        entered_at = None
        for e in evs:
            if e.kind == "enter":
                entered_at = e.occurred_at
            elif e.kind == "exit" and entered_at is not None:
                durations[gid].append((e.occurred_at - entered_at).total_seconds() / 3600.0)
                entered_at = None
        if entered_at is not None:
            open_visits[gid] += 1

    out = []
    for gid in names:
        d = durations.get(gid, [])
        out.append(
            DwellStats(
                geofence_id=gid,
                geofence_name=names[gid],
                completed_visits=len(d),
                in_progress=open_visits.get(gid, 0),
                mean_hours=statistics.fmean(d) if d else None,
                median_hours=statistics.median(d) if d else None,
                p90_hours=_percentile(d, 0.9) if d else None,
                max_hours=max(d) if d else None,
                durations_hours=[round(x, 3) for x in d],
            )
        )
    return sorted(out, key=lambda s: s.geofence_name)
