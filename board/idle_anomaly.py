"""Pure-function detector for sustained unscheduled idle GPUs on shared clusters."""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence, Set

from .replenish_gate import parse_iso_utc


def detect_idle_anomaly(
    cluster_snapshots: Sequence[Mapping[str, Any]],
    approved_pending_count: int,
    min_idle_seconds: int = 300,
    max_gap_seconds: int = 180,
) -> Optional[str]:
    """Alert only when a GPU stays continuously free without telemetry gaps while approved work waits."""
    if approved_pending_count <= 0 or len(cluster_snapshots) < 2:
        return None

    ordered = sorted(cluster_snapshots, key=lambda s: parse_iso_utc(str(s["ts"])))
    latest_ts = parse_iso_utc(str(ordered[-1]["ts"]))
    sustained_gpus: Set[int] = {int(g) for g in (ordered[-1].get("free_gpu_ids") or [])}
    if not sustained_gpus:
        return None

    prev_ts = latest_ts
    earliest_ts = latest_ts
    for snap in reversed(ordered[:-1]):
        snap_ts = parse_iso_utc(str(snap["ts"]))
        if max_gap_seconds > 0 and (prev_ts - snap_ts).total_seconds() > float(max_gap_seconds):
            break
        snap_free = {int(g) for g in (snap.get("free_gpu_ids") or [])}
        common = sustained_gpus & snap_free
        if not common:
            break
        sustained_gpus = common
        earliest_ts = snap_ts
        prev_ts = snap_ts

    idle_seconds = (latest_ts - earliest_ts).total_seconds()
    if idle_seconds < float(min_idle_seconds):
        return None

    gpu_list = ", ".join(f"#{g}" for g in sorted(sustained_gpus))
    idle_mins = int(idle_seconds // 60)
    return (
        f"集群空闲卡（{gpu_list}）已持续 {idle_mins} 分钟未拉起我方待跑任务"
        f"（待跑 {approved_pending_count} 项），请检查调度守护进程。"
    )
