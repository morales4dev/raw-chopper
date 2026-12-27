"""Writers for the breakdown (escaleta): JSON for feat3, Markdown for people."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Sequence

from .slots import Slot

FORMAT_VERSION = 1


@dataclass(frozen=True)
class BreakdownSettings:
    min_slot: float
    max_slot: float
    beats_per_bar: int
    target_duration: float | None


@dataclass(frozen=True)
class Breakdown:
    source: Path
    track_duration: float
    breakdown_duration: float
    tempo: float
    beat_times: tuple[float, ...]
    slots: tuple[Slot, ...]
    settings: BreakdownSettings
    warnings: tuple[str, ...]


def breakdown_to_dict(breakdown: Breakdown) -> dict:
    settings = breakdown.settings
    return {
        "format_version": FORMAT_VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": str(breakdown.source),
        "track_duration": round(breakdown.track_duration, 3),
        "breakdown_duration": round(breakdown.breakdown_duration, 3),
        "tempo_bpm": round(breakdown.tempo, 2),
        "settings": {
            "min_slot": settings.min_slot,
            "max_slot": settings.max_slot,
            "beats_per_bar": settings.beats_per_bar,
            "target_duration": settings.target_duration,
        },
        "warnings": list(breakdown.warnings),
        "beats": [round(time, 3) for time in breakdown.beat_times],
        "slots": [
            {
                "index": slot.index,
                "start": round(slot.start, 3),
                "end": round(slot.end, 3),
                "duration": round(slot.duration, 3),
                "energy": round(slot.energy, 3),
                "beat_count": slot.beat_count,
                "anchor": slot.anchor,
            }
            for slot in breakdown.slots
        ],
    }


def write_json(path: Path, breakdown: Breakdown) -> None:
    path.write_text(
        json.dumps(breakdown_to_dict(breakdown), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def write_markdown(path: Path, breakdown: Breakdown) -> None:
    settings = breakdown.settings
    target = f"{settings.target_duration:g} seconds" if settings.target_duration else "full track"
    lines = [
        f"# feat2 breakdown (escaleta): `{breakdown.source.name}`",
        "",
        f"- Generated: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- Source: `{breakdown.source}`",
        f"- Track duration reported by ffprobe: {breakdown.track_duration:.3f} seconds",
        f"- Breakdown duration: {breakdown.breakdown_duration:.3f} seconds ({target})",
        f"- Estimated tempo: {breakdown.tempo:.1f} BPM",
        f"- Detected beats: {len(breakdown.beat_times)}",
        f"- Slot limits: {settings.min_slot:g}–{settings.max_slot:g} seconds",
        f"- Beats per bar (assumed, counted from the first detected beat): {settings.beats_per_bar}",
        f"- Slots: {len(breakdown.slots)}",
        (
            "- Note: tempo, beats and energy are heuristic estimates. Energy is the mean RMS "
            "loudness normalized within this track (0 = quietest beat, 1 = loudest)."
        ),
        "",
    ]
    if breakdown.warnings:
        lines.extend(["## Warnings", ""])
        lines.extend(f"- {warning}" for warning in breakdown.warnings)
        lines.append("")
    lines.extend(
        [
            "## Slots",
            "",
            "| Slot | Start | End | Duration | Energy | Beats | Snapped to |",
            "|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for slot in breakdown.slots:
        lines.append(
            f"| {slot.index} | {slot.start:.3f}s | {slot.end:.3f}s | {slot.duration:.3f}s "
            f"| {slot.energy:.2f} | {slot.beat_count} | {slot.anchor} |"
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_run_summary(path: Path, breakdowns: Sequence[tuple[Breakdown, Path]]) -> None:
    lines = [
        "# feat2 run summary",
        "",
        f"- Run time: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- Tracks processed: {len(breakdowns)}",
        "",
        "| Track | Tempo | Slots | Breakdown |",
        "|---|---:|---:|---|",
    ]
    for breakdown, json_path in breakdowns:
        lines.append(
            f"| `{breakdown.source.name}` | {breakdown.tempo:.1f} BPM "
            f"| {len(breakdown.slots)} | `{json_path.name}` |"
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
