from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from rawchopper_common import (
    collect_files,
    create_run_directory,
    positive_float,
    probe_duration,
    require_executables,
)

from .report import Breakdown, BreakdownSettings, write_json, write_markdown, write_run_summary
from .slots import build_slots

AUDIO_EXTENSIONS = {
    ".aac",
    ".aif",
    ".aiff",
    ".flac",
    ".m4a",
    ".mp3",
    ".ogg",
    ".opus",
    ".wav",
}
DEFAULT_INPUT = Path("gallery/music")
DEFAULT_OUTPUT = Path("gallery/export")


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least one")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="feat2",
        description=(
            "Analyze music tracks and write a breakdown (escaleta): "
            "consecutive beat-aligned slots to be filled with clips later."
        ),
    )
    parser.add_argument(
        "--input",
        dest="inputs",
        action="append",
        type=Path,
        help=(
            "Audio file or directory to scan recursively; repeat to add inputs "
            f"(default: {DEFAULT_INPUT})"
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Base directory for run folders (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--min-slot",
        type=positive_float,
        default=2.0,
        metavar="SECONDS",
        help="Shortest slot, used for the loudest passages (default: 2)",
    )
    parser.add_argument(
        "--max-slot",
        type=positive_float,
        default=6.0,
        metavar="SECONDS",
        help="Longest slot, used for the quietest passages (default: 6)",
    )
    parser.add_argument(
        "--beats-per-bar",
        type=_positive_int,
        default=4,
        metavar="N",
        help="Beats per bar; slot ends prefer bar starts (default: 4)",
    )
    parser.add_argument(
        "--target-duration",
        type=positive_float,
        default=None,
        metavar="SECONDS",
        help="Only break down the first SECONDS of each track (default: full track)",
    )
    return parser


def breakdown_track(source: Path, args: argparse.Namespace, ffmpeg: str, ffprobe: str) -> Breakdown:
    from .analysis import analyze_samples, decode_audio

    track_duration = probe_duration(source, ffprobe)
    breakdown_duration = track_duration
    warnings: list[str] = []
    if args.target_duration is not None:
        if args.target_duration > track_duration:
            warnings.append(
                f"Target duration {args.target_duration:g}s exceeds the track "
                f"({track_duration:.3f}s); the full track was used."
            )
        else:
            breakdown_duration = args.target_duration

    analysis = analyze_samples(decode_audio(ffmpeg, source))
    if not analysis.beat_times:
        warnings.append(
            "No beats were detected; slots use fixed lengths that are not aligned to the music."
        )

    slots = build_slots(
        analysis.beat_times,
        analysis.beat_energies,
        breakdown_duration,
        args.min_slot,
        args.max_slot,
        args.beats_per_bar,
    )
    if slots and slots[-1].duration > args.max_slot + 1e-6:
        warnings.append(
            f"The last slot lasts {slots[-1].duration:.3f}s, more than --max-slot, "
            "because the remainder could not be split within the limits."
        )
    if breakdown_duration < args.min_slot:
        warnings.append("The breakdown is shorter than --min-slot; it contains a single slot.")

    return Breakdown(
        source=source,
        track_duration=track_duration,
        breakdown_duration=breakdown_duration,
        tempo=analysis.tempo,
        beat_times=tuple(time for time in analysis.beat_times if time < breakdown_duration),
        slots=tuple(slots),
        settings=BreakdownSettings(
            min_slot=args.min_slot,
            max_slot=args.max_slot,
            beats_per_bar=args.beats_per_bar,
            target_duration=args.target_duration,
        ),
        warnings=tuple(warnings),
    )


def run(args: argparse.Namespace) -> Path:
    if args.max_slot < args.min_slot:
        raise ValueError("--max-slot must be greater than or equal to --min-slot")
    inputs = args.inputs or [DEFAULT_INPUT]
    tracks = collect_files(inputs, AUDIO_EXTENSIONS, "audio")
    tools = require_executables("ffmpeg", "ffprobe")

    run_directory = create_run_directory(args.output_dir, prefix="escaleta")
    written: list[tuple[Breakdown, Path]] = []
    for track_index, source in enumerate(tracks, start=1):
        print(f"Analyzing [{track_index}/{len(tracks)}]: {source}", file=sys.stderr)
        breakdown = breakdown_track(source, args, tools["ffmpeg"], tools["ffprobe"])
        base_name = f"{track_index:03d}_{source.stem}.escaleta"
        json_path = run_directory / f"{base_name}.json"
        write_json(json_path, breakdown)
        write_markdown(run_directory / f"{base_name}.md", breakdown)
        written.append((breakdown, json_path))
        print(
            f"  {len(breakdown.slots)} slots, {breakdown.tempo:.1f} BPM: {json_path}",
            file=sys.stderr,
        )

    write_run_summary(run_directory / "summary.md", written)
    return run_directory


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        output = run(args)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: error: {exc}\n")
    print(f"Finished. Breakdowns and summary: {output}")
    return 0
