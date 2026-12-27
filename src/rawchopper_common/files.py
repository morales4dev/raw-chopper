"""Input discovery and output folder helpers."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence


def collect_files(inputs: Sequence[Path], extensions: Iterable[str], kind: str) -> list[Path]:
    """Return supported files from files/directories (recursive), deduplicated and sorted."""
    allowed = {extension.lower() for extension in extensions}
    found: dict[Path, Path] = {}
    for input_path in inputs:
        if not input_path.exists():
            raise FileNotFoundError(f"input path does not exist: {input_path}")
        if input_path.is_file():
            if input_path.suffix.lower() not in allowed:
                raise ValueError(f"unsupported {kind} extension: {input_path}")
            found[input_path.resolve()] = input_path
            continue
        if not input_path.is_dir():
            raise ValueError(f"input path is neither a file nor a directory: {input_path}")
        for path in sorted(input_path.rglob("*")):
            if path.is_file() and path.suffix.lower() in allowed:
                found[path.resolve()] = path
    if not found:
        raise ValueError(f"no supported {kind} files found in the input path(s)")
    return [found[key] for key in sorted(found)]


def create_run_directory(output_base: Path, prefix: str = "run") -> Path:
    run_name = datetime.now().astimezone().strftime(f"{prefix}-%Y%m%d-%H%M%S-%f")
    run_directory = output_base / run_name
    run_directory.mkdir(parents=True, exist_ok=False)
    return run_directory
