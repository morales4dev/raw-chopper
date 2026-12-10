from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Sequence

import cv2
from scenedetect import ContentDetector, detect


VIDEO_EXTENSIONS = {
    ".avi",
    ".m2ts",
    ".m4v",
    ".mkv",
    ".mov",
    ".mp4",
    ".mts",
    ".webm",
}
DEFAULT_INPUT = Path("gallery/video")
DEFAULT_OUTPUT = Path("gallery/export")


@dataclass(frozen=True)
class Detection:
    timestamp: float
    detector: str
    criterion: str


@dataclass(frozen=True)
class Candidate:
    timestamp: float
    criteria: tuple[str, ...]


@dataclass(frozen=True)
class ClipRecord:
    source: Path
    output: Path
    event_time: float
    requested_start: float
    requested_end: float
    criteria: tuple[str, ...]


@dataclass(frozen=True)
class SourceResult:
    source: Path
    duration: float
    opencv_detections: int
    scenedetect_detections: int
    candidate_count: int
    cooldown_skipped: int
    clips: tuple[ClipRecord, ...]


def _positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than zero")
    return parsed


def _nonnegative_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than or equal to zero")
    return parsed


def _unit_interval_float(value: str) -> float:
    parsed = _nonnegative_float(value)
    if parsed > 1:
        raise argparse.ArgumentTypeError("must be between zero and one")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="feat1",
        description="Detect visual-change candidates and extract short clips without re-encoding.",
    )
    parser.add_argument(
        "--input",
        dest="inputs",
        action="append",
        type=Path,
        help=(
            "Video file or directory to scan recursively; repeat to add inputs "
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
        "--mode",
        choices=("opencv", "pyscenedetect", "or", "and"),
        default="or",
        help="Detection decision mode (default: or)",
    )
    parser.add_argument(
        "--clip-duration",
        type=_positive_float,
        default=4.0,
        metavar="SECONDS",
        help="Target clip duration (default: 4)",
    )
    parser.add_argument(
        "--cooldown",
        type=_nonnegative_float,
        default=15.0,
        metavar="SECONDS",
        help="Minimum gap between selected event times (default: 15; 0 disables it)",
    )
    parser.add_argument(
        "--tolerance",
        type=_nonnegative_float,
        default=1.0,
        metavar="SECONDS",
        help="Maximum detector time difference for OR grouping / AND matching (default: 1)",
    )
    parser.add_argument(
        "--opencv-sample-interval",
        type=_positive_float,
        default=0.5,
        metavar="SECONDS",
        help="Interval between frames analyzed by the OpenCV heuristic (default: 0.5)",
    )
    parser.add_argument(
        "--opencv-diff-threshold",
        type=_unit_interval_float,
        default=0.20,
        metavar="0_TO_1",
        help="Mean normalized grayscale difference threshold (default: 0.20)",
    )
    parser.add_argument(
        "--opencv-brightness-threshold",
        type=_unit_interval_float,
        default=0.10,
        metavar="0_TO_1",
        help="Normalized mean-brightness-change threshold (default: 0.10)",
    )
    parser.add_argument(
        "--scenedetect-threshold",
        type=_positive_float,
        default=27.0,
        metavar="VALUE",
        help="PySceneDetect ContentDetector threshold (default: 27)",
    )
    return parser


def collect_video_files(inputs: Sequence[Path]) -> list[Path]:
    found: dict[Path, Path] = {}
    for input_path in inputs:
        if not input_path.exists():
            raise FileNotFoundError(f"input path does not exist: {input_path}")
        if input_path.is_file():
            if input_path.suffix.lower() not in VIDEO_EXTENSIONS:
                raise ValueError(f"unsupported video extension: {input_path}")
            resolved = input_path.resolve()
            found[resolved] = input_path
            continue
        if not input_path.is_dir():
            raise ValueError(f"input path is neither a file nor a directory: {input_path}")
        for path in sorted(input_path.rglob("*")):
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS:
                resolved = path.resolve()
                found[resolved] = path
    if not found:
        raise ValueError("no supported video files found in the input path(s)")
    return [found[key] for key in sorted(found)]


def probe_duration(video_path: Path, ffprobe: str) -> float:
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        message = result.stderr.strip() or "ffprobe did not provide an error message"
        raise RuntimeError(f"ffprobe failed for {video_path}: {message}")
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(
            f"ffprobe returned no usable duration for {video_path}: {result.stdout.strip()!r}"
        ) from exc
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError(f"ffprobe returned an invalid duration for {video_path}: {duration}")
    return duration


def detect_with_opencv(
    video_path: Path,
    sample_interval: float,
    difference_threshold: float,
    brightness_threshold: float,
) -> list[Detection]:
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"OpenCV could not open video: {video_path}")

    fps = capture.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(fps) or fps <= 0:
        capture.release()
        raise RuntimeError(f"OpenCV returned an invalid frame rate for {video_path}: {fps}")

    frame_step = max(1, round(fps * sample_interval))
    events: list[Detection] = []
    previous_gray = None
    frame_index = 0

    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break

            if frame_index % frame_step == 0:
                height, width = frame.shape[:2]
                scale = min(1.0, 320.0 / max(height, width))
                if scale < 1.0:
                    frame = cv2.resize(
                        frame,
                        (max(1, round(width * scale)), max(1, round(height * scale))),
                        interpolation=cv2.INTER_AREA,
                    )
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

                if previous_gray is not None:
                    difference = cv2.absdiff(previous_gray, gray)
                    difference_score = cv2.mean(difference)[0] / 255.0
                    previous_brightness = cv2.mean(previous_gray)[0] / 255.0
                    brightness = cv2.mean(gray)[0] / 255.0
                    brightness_delta = abs(brightness - previous_brightness)
                    criteria: list[str] = []
                    if difference_score >= difference_threshold:
                        criteria.append(
                            "OpenCV grayscale frame difference "
                            f"{difference_score:.3f} >= {difference_threshold:.3f}"
                        )
                    if brightness_delta >= brightness_threshold:
                        criteria.append(
                            "OpenCV mean brightness change "
                            f"{brightness_delta:.3f} >= {brightness_threshold:.3f}"
                        )
                    if criteria:
                        events.append(
                            Detection(
                                timestamp=frame_index / fps,
                                detector="OpenCV",
                                criterion="; ".join(criteria),
                            )
                        )
                previous_gray = gray
            frame_index += 1
    finally:
        capture.release()

    if frame_index == 0:
        raise RuntimeError(f"OpenCV found no readable frames in {video_path}")
    return events


def detect_with_pyscenedetect(video_path: Path, threshold: float) -> list[Detection]:
    scenes = detect(
        str(video_path),
        ContentDetector(threshold=threshold),
        show_progress=True,
    )
    if not scenes:
        return []
    return [
        Detection(
            timestamp=scene_start.get_seconds(),
            detector="PySceneDetect",
            criterion=f"ContentDetector scene boundary (threshold {threshold:g})",
        )
        for scene_start, _scene_end in scenes[1:]
    ]


def combine_detections(
    mode: str,
    opencv_events: Sequence[Detection],
    scenedetect_events: Sequence[Detection],
    tolerance: float,
) -> list[Candidate]:
    if mode == "opencv":
        return [
            Candidate(event.timestamp, (event.criterion,))
            for event in opencv_events
        ]
    if mode == "pyscenedetect":
        return [
            Candidate(event.timestamp, (event.criterion,))
            for event in scenedetect_events
        ]

    possible_pairs = sorted(
        (
            (abs(opencv_event.timestamp - scene_event.timestamp), opencv_index, scene_index)
            for opencv_index, opencv_event in enumerate(opencv_events)
            for scene_index, scene_event in enumerate(scenedetect_events)
            if abs(opencv_event.timestamp - scene_event.timestamp) <= tolerance
        ),
        key=lambda pair: (pair[0], pair[1], pair[2]),
    )
    used_opencv: set[int] = set()
    used_scenedetect: set[int] = set()
    paired_candidates: list[Candidate] = []

    for _difference, opencv_index, scene_index in possible_pairs:
        if opencv_index in used_opencv or scene_index in used_scenedetect:
            continue
        used_opencv.add(opencv_index)
        used_scenedetect.add(scene_index)
        opencv_event = opencv_events[opencv_index]
        scene_event = scenedetect_events[scene_index]
        paired_candidates.append(
            Candidate(
                timestamp=(opencv_event.timestamp + scene_event.timestamp) / 2.0,
                criteria=(opencv_event.criterion, scene_event.criterion),
            )
        )

    if mode == "and":
        return sorted(paired_candidates, key=lambda candidate: candidate.timestamp)

    if mode == "or":
        candidates = paired_candidates[:]
        candidates.extend(
            Candidate(event.timestamp, (event.criterion,))
            for index, event in enumerate(opencv_events)
            if index not in used_opencv
        )
        candidates.extend(
            Candidate(event.timestamp, (event.criterion,))
            for index, event in enumerate(scenedetect_events)
            if index not in used_scenedetect
        )
        return sorted(candidates, key=lambda candidate: candidate.timestamp)

    raise ValueError(f"unsupported detection mode: {mode}")


def apply_cooldown(
    candidates: Sequence[Candidate], cooldown: float
) -> tuple[list[Candidate], int]:
    accepted: list[Candidate] = []
    skipped = 0
    last_selected_time: float | None = None
    for candidate in sorted(candidates, key=lambda item: item.timestamp):
        if (
            last_selected_time is not None
            and candidate.timestamp - last_selected_time < cooldown
        ):
            skipped += 1
            continue
        accepted.append(candidate)
        last_selected_time = candidate.timestamp
    return accepted, skipped


def clip_window(event_time: float, clip_duration: float, video_duration: float) -> tuple[float, float]:
    duration = min(clip_duration, video_duration)
    start = min(max(0.0, event_time - duration / 2.0), video_duration - duration)
    return start, start + duration


def extract_clip(
    ffmpeg: str,
    source: Path,
    destination: Path,
    start: float,
    duration: float,
) -> None:
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-n",
        "-ss",
        f"{start:.3f}",
        "-i",
        str(source),
        "-t",
        f"{duration:.3f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c",
        "copy",
        str(destination),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        message = result.stderr.strip() or "ffmpeg did not provide an error message"
        raise RuntimeError(f"ffmpeg failed for {source}: {message}")


def _display_path(path: Path) -> str:
    return str(path)


def write_summary(
    summary_path: Path,
    *,
    mode: str,
    inputs: Sequence[Path],
    output_directory: Path,
    clip_duration: float,
    cooldown: float,
    tolerance: float,
    opencv_sample_interval: float,
    opencv_difference_threshold: float,
    opencv_brightness_threshold: float,
    scenedetect_threshold: float,
    results: Sequence[SourceResult],
) -> None:
    lines = [
        "# feat1 extraction summary",
        "",
        f"- Run time: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- Detection mode: `{mode}`",
        f"- Input path(s): {', '.join(f'`{_display_path(path)}`' for path in inputs)}",
        f"- Output directory: `{_display_path(output_directory)}`",
        f"- Target clip duration: {clip_duration:g} seconds",
        f"- Cooldown: {cooldown:g} seconds after each selected event time",
        f"- Detector time tolerance: {tolerance:g} seconds",
        f"- OpenCV sample interval: {opencv_sample_interval:g} seconds",
        f"- OpenCV grayscale difference threshold: {opencv_difference_threshold:g}",
        f"- OpenCV brightness-change threshold: {opencv_brightness_threshold:g}",
        f"- PySceneDetect ContentDetector threshold: {scenedetect_threshold:g}",
        "- Extraction: FFmpeg stream copy (`-c copy`); video/audio streams are not re-encoded.",
        (
            "- Timing note: the start/end values below are requested boundaries. "
            "Stream-copy seeking may adjust the effective cut to a nearby keyframe."
        ),
        "",
    ]

    total_clips = sum(len(result.clips) for result in results)
    total_skipped = sum(result.cooldown_skipped for result in results)
    lines.extend(
        [
            "## Overall result",
            "",
            f"- Source videos processed: {len(results)}",
            f"- Clips extracted: {total_clips}",
            f"- Candidates skipped by cooldown: {total_skipped}",
            "",
        ]
    )

    for result in results:
        lines.extend(
            [
                f"## Source: `{_display_path(result.source)}`",
                "",
                f"- Video duration reported by ffprobe: {result.duration:.3f} seconds",
                f"- OpenCV detections: {result.opencv_detections}",
                f"- PySceneDetect detections: {result.scenedetect_detections}",
                f"- Combined candidates before cooldown: {result.candidate_count}",
                f"- Candidates skipped by cooldown: {result.cooldown_skipped}",
                "",
            ]
        )
        if not result.clips:
            lines.extend(["No clips were selected for this source.", ""])
            continue
        lines.extend(
            [
                "| Clip | Requested start | Requested end | Event time | Selection criterion | Cooldown |",
                "|---|---:|---:|---:|---|---:|",
            ]
        )
        for clip in result.clips:
            criteria = "<br>".join(clip.criteria).replace("|", "\\|")
            lines.append(
                f"| `{clip.output.name}` | {clip.requested_start:.3f}s "
                f"| {clip.requested_end:.3f}s | {clip.event_time:.3f}s "
                f"| {criteria} | {cooldown:g}s |"
            )
        lines.append("")

    summary_path.write_text("\n".join(lines), encoding="utf-8")


def create_run_directory(output_base: Path) -> Path:
    run_name = datetime.now().astimezone().strftime("run-%Y%m%d-%H%M%S-%f")
    run_directory = output_base / run_name
    run_directory.mkdir(parents=True, exist_ok=False)
    return run_directory


def run(args: argparse.Namespace) -> Path:
    inputs = args.inputs or [DEFAULT_INPUT]
    video_files = collect_video_files(inputs)
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if ffmpeg is None or ffprobe is None:
        missing = [name for name, path in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe)) if path is None]
        raise RuntimeError(
            f"required executable(s) not found: {', '.join(missing)}; "
            "install the FFmpeg utilities and verify they are on PATH"
        )

    run_directory = create_run_directory(args.output_dir)
    results: list[SourceResult] = []

    for source_index, source in enumerate(video_files, start=1):
        print(f"Analyzing [{source_index}/{len(video_files)}]: {source}", file=sys.stderr)
        duration = probe_duration(source, ffprobe)

        opencv_events: list[Detection] = []
        scenedetect_events: list[Detection] = []
        if args.mode in ("opencv", "or", "and"):
            opencv_events = detect_with_opencv(
                source,
                sample_interval=args.opencv_sample_interval,
                difference_threshold=args.opencv_diff_threshold,
                brightness_threshold=args.opencv_brightness_threshold,
            )
        if args.mode in ("pyscenedetect", "or", "and"):
            scenedetect_events = detect_with_pyscenedetect(
                source,
                threshold=args.scenedetect_threshold,
            )

        candidates = combine_detections(
            args.mode,
            opencv_events,
            scenedetect_events,
            args.tolerance,
        )
        selected, skipped = apply_cooldown(candidates, args.cooldown)
        clips: list[ClipRecord] = []
        source_output_directory = run_directory / f"{source_index:03d}_{source.stem}"
        source_output_directory.mkdir(parents=True, exist_ok=True)

        for clip_index, candidate in enumerate(selected, start=1):
            start, end = clip_window(candidate.timestamp, args.clip_duration, duration)
            output_path = source_output_directory / (
                f"{source.stem}_clip_{clip_index:03d}_t{start:09.3f}{source.suffix.lower()}"
            )
            extract_clip(
                ffmpeg,
                source,
                output_path,
                start=start,
                duration=end - start,
            )
            clips.append(
                ClipRecord(
                    source=source,
                    output=output_path,
                    event_time=candidate.timestamp,
                    requested_start=start,
                    requested_end=end,
                    criteria=candidate.criteria,
                )
            )
            print(f"  Extracted: {output_path}", file=sys.stderr)

        results.append(
            SourceResult(
                source=source,
                duration=duration,
                opencv_detections=len(opencv_events),
                scenedetect_detections=len(scenedetect_events),
                candidate_count=len(candidates),
                cooldown_skipped=skipped,
                clips=tuple(clips),
            )
        )

    write_summary(
        run_directory / "summary.md",
        mode=args.mode,
        inputs=inputs,
        output_directory=run_directory,
        clip_duration=args.clip_duration,
        cooldown=args.cooldown,
        tolerance=args.tolerance,
        opencv_sample_interval=args.opencv_sample_interval,
        opencv_difference_threshold=args.opencv_diff_threshold,
        opencv_brightness_threshold=args.opencv_brightness_threshold,
        scenedetect_threshold=args.scenedetect_threshold,
        results=results,
    )
    return run_directory


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        output = run(args)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: error: {exc}\n")
    print(f"Finished. Clips and summary: {output}")
    return 0
