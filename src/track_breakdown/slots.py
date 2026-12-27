"""Pure logic that turns a beat grid into a breakdown of clip slots."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

# Floating-point tolerance used when comparing times.
EPSILON = 1e-6
# Energy assumed when no beat information is available for a region.
NEUTRAL_ENERGY = 0.5
# Beat trackers jitter by a few milliseconds; a bar 1.99 s away still counts as 2 s.
SNAP_TOLERANCE = 0.1


@dataclass(frozen=True)
class Slot:
    index: int
    start: float
    end: float
    energy: float
    beat_count: int
    anchor: str  # "bar", "beat", "free" or "end": what the slot end was snapped to

    @property
    def duration(self) -> float:
        return self.end - self.start


def mean_energy(
    beat_times: Sequence[float],
    beat_energies: Sequence[float],
    start: float,
    end: float,
) -> tuple[float, int]:
    """Mean energy and number of beats inside [start, end)."""
    values = [
        energy
        for time, energy in zip(beat_times, beat_energies)
        if start - EPSILON <= time < end - EPSILON
    ]
    if not values:
        return NEUTRAL_ENERGY, 0
    return sum(values) / len(values), len(values)


def target_slot_duration(energy: float, min_slot: float, max_slot: float) -> float:
    """High energy -> short slots (min_slot); low energy -> long slots (max_slot)."""
    clamped = min(1.0, max(0.0, energy))
    return max_slot - clamped * (max_slot - min_slot)


def _closest(times: Sequence[float], target: float, low: float, high: float) -> float | None:
    inside = [time for time in times if low - EPSILON <= time <= high + EPSILON]
    if not inside:
        return None
    return min(inside, key=lambda time: (abs(time - target), time))


def build_slots(
    beat_times: Sequence[float],
    beat_energies: Sequence[float],
    duration: float,
    min_slot: float,
    max_slot: float,
    beats_per_bar: int = 4,
) -> list[Slot]:
    """Split [0, duration] into consecutive slots aligned with the beat grid.

    - Each slot lasts between ``min_slot`` and ``max_slot`` seconds whenever the
      track length allows it. The only exceptions are a track shorter than
      ``min_slot`` (one slot covering it) and a remainder that cannot be split
      within the limits (absorbed by the last slot, which then exceeds ``max_slot``).
    - The desired length of each slot depends on the energy of the beats in its
      look-ahead window: louder passages produce shorter slots.
    - Slot ends snap to the closest bar start (every ``beats_per_bar`` beats,
      counting from the first detected beat), then to the closest beat, and
      only fall back to a free position when no beat lies within the limits.
      Snapping accepts grid points up to ``SNAP_TOLERANCE`` outside the limits
      to absorb beat-tracker jitter.
    """
    if duration <= 0:
        raise ValueError("duration must be greater than zero")
    if min_slot <= 0 or max_slot < min_slot:
        raise ValueError("slot limits must satisfy 0 < min_slot <= max_slot")
    if beats_per_bar < 1:
        raise ValueError("beats_per_bar must be at least one")
    if len(beat_times) != len(beat_energies):
        raise ValueError("beat_times and beat_energies must have the same length")

    beats = sorted(
        (time, energy)
        for time, energy in zip(beat_times, beat_energies)
        if 0 <= time < duration
    )
    times = [time for time, _energy in beats]
    energies = [energy for _time, energy in beats]
    bar_starts = times[::beats_per_bar]

    slots: list[Slot] = []
    start = 0.0
    while duration - start > EPSILON:
        remaining = duration - start
        low = start + min_slot
        high = min(start + max_slot, duration - min_slot)

        if low > high + EPSILON:
            # The remainder cannot be split into two slots of at least min_slot.
            end = duration
            anchor = "end"
        else:
            window_energy, _ = mean_energy(times, energies, start, start + max_slot)
            target = start + target_slot_duration(window_energy, min_slot, max_slot)
            # Grid points may sit slightly outside [min_slot, max_slot] (jitter),
            # but the remainder of the track must never drop below min_slot.
            snap_low = max(low - SNAP_TOLERANCE, start + EPSILON * 2)
            snap_high = min(start + max_slot + SNAP_TOLERANCE, duration - min_slot)
            end_bar = _closest(bar_starts, target, snap_low, snap_high)
            end_beat = _closest(times, target, snap_low, snap_high)
            if end_bar is not None:
                end, anchor = end_bar, "bar"
            elif end_beat is not None:
                end, anchor = end_beat, "beat"
            else:
                end, anchor = min(max(target, low), high), "free"
            # If the rest of the track fits in one slot and that is closer to the
            # desired length, close the breakdown here instead of splitting it.
            if remaining <= max_slot + EPSILON and abs(duration - target) <= abs(end - target):
                end, anchor = duration, "end"

        energy, beat_count = mean_energy(times, energies, start, end)
        slots.append(
            Slot(
                index=len(slots) + 1,
                start=start,
                end=end,
                energy=energy,
                beat_count=beat_count,
                anchor=anchor,
            )
        )
        start = end
    return slots
