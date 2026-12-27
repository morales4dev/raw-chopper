"""FFmpeg/ffprobe helpers."""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path


def require_executables(*names: str) -> dict[str, str]:
    """Locate external executables on PATH or raise a descriptive error."""
    located = {name: shutil.which(name) for name in names}
    missing = [name for name, path in located.items() if path is None]
    if missing:
        raise RuntimeError(
            f"required executable(s) not found: {', '.join(missing)}; "
            "install the FFmpeg utilities and verify they are on PATH"
        )
    return {name: path for name, path in located.items() if path is not None}


def probe_duration(media_path: Path, ffprobe: str) -> float:
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        message = result.stderr.strip() or "ffprobe did not provide an error message"
        raise RuntimeError(f"ffprobe failed for {media_path}: {message}")
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(
            f"ffprobe returned no usable duration for {media_path}: {result.stdout.strip()!r}"
        ) from exc
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError(f"ffprobe returned an invalid duration for {media_path}: {duration}")
    return duration
