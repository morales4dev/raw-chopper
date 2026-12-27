"""Audio decoding (FFmpeg) and beat/energy analysis (librosa)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SAMPLE_RATE = 22050
HOP_LENGTH = 512


@dataclass(frozen=True)
class TrackAnalysis:
    tempo: float
    beat_times: tuple[float, ...]
    beat_energies: tuple[float, ...]


def decode_audio(ffmpeg: str, source: Path, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Decode any FFmpeg-readable audio file to mono float32 samples."""
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "f32le",
        "-",
    ]
    result = subprocess.run(command, capture_output=True, check=False)
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip() or "ffmpeg did not provide an error message"
        raise RuntimeError(f"ffmpeg could not decode {source}: {message}")
    samples = np.frombuffer(result.stdout, dtype="<f4").astype(np.float32)
    if samples.size == 0:
        raise RuntimeError(f"ffmpeg decoded no audio samples from {source}")
    return samples


def normalize(values: np.ndarray) -> np.ndarray:
    """Scale to 0..1 across the track; a flat signal maps to 0.5."""
    if values.size == 0:
        return values
    low = float(values.min())
    high = float(values.max())
    if high - low <= 1e-12:
        return np.full(values.shape, 0.5, dtype=float)
    return (values - low) / (high - low)


def beat_energies(rms: np.ndarray, beat_frames: np.ndarray) -> np.ndarray:
    """Mean RMS between each beat and the next (the last beat runs to the end)."""
    boundaries = list(beat_frames) + [rms.size]
    means = []
    for first, last in zip(boundaries[:-1], boundaries[1:]):
        segment = rms[int(first) : max(int(first) + 1, int(last))]
        means.append(float(segment.mean()) if segment.size else 0.0)
    return normalize(np.asarray(means, dtype=float))


def analyze_samples(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> TrackAnalysis:
    import librosa  # imported lazily: heavy import, not needed for --help or tests

    # trim=False keeps the beats of quiet intros/outros; librosa's default drops
    # weak leading/trailing beats, which would leave those passages without a grid.
    tempo, beat_frames = librosa.beat.beat_track(
        y=samples, sr=sample_rate, hop_length=HOP_LENGTH, units="frames", trim=False
    )
    beat_frames = np.asarray(beat_frames, dtype=int)
    tempo_value = float(np.atleast_1d(tempo)[0]) if np.size(tempo) else 0.0
    rms = librosa.feature.rms(y=samples, hop_length=HOP_LENGTH)[0]
    times = librosa.frames_to_time(beat_frames, sr=sample_rate, hop_length=HOP_LENGTH)
    energies = beat_energies(rms, beat_frames)
    return TrackAnalysis(
        tempo=tempo_value,
        beat_times=tuple(float(time) for time in times),
        beat_energies=tuple(float(energy) for energy in energies),
    )
