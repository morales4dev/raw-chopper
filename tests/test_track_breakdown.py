import unittest

import numpy as np

from track_breakdown.analysis import beat_energies, normalize
from track_breakdown.slots import build_slots, target_slot_duration


def regular_beats(bpm: float, duration: float) -> list[float]:
    period = 60.0 / bpm
    return [index * period for index in range(int(duration / period) + 1) if index * period < duration]


class SlotInvariantsMixin:
    def assert_covers(self, slots, duration):
        self.assertAlmostEqual(slots[0].start, 0.0)
        self.assertAlmostEqual(slots[-1].end, duration)
        for previous, current in zip(slots, slots[1:]):
            self.assertAlmostEqual(previous.end, current.start)
        self.assertEqual([slot.index for slot in slots], list(range(1, len(slots) + 1)))


class TargetDurationTests(unittest.TestCase):
    def test_energy_maps_inversely_to_duration(self):
        self.assertEqual(target_slot_duration(0.0, 2.0, 6.0), 6.0)
        self.assertEqual(target_slot_duration(1.0, 2.0, 6.0), 2.0)
        self.assertEqual(target_slot_duration(0.5, 2.0, 6.0), 4.0)

    def test_energy_is_clamped(self):
        self.assertEqual(target_slot_duration(3.0, 2.0, 6.0), 2.0)
        self.assertEqual(target_slot_duration(-1.0, 2.0, 6.0), 6.0)


class BuildSlotsTests(SlotInvariantsMixin, unittest.TestCase):
    def test_slots_cover_track_and_respect_limits(self):
        beats = regular_beats(120, 60.0)
        slots = build_slots(beats, [0.5] * len(beats), 60.0, 2.0, 6.0)
        self.assert_covers(slots, 60.0)
        for slot in slots:
            self.assertGreaterEqual(slot.duration, 2.0 - 1e-9)
            self.assertLessEqual(slot.duration, 6.0 + 1e-9)

    def test_ends_snap_to_bar_starts(self):
        # 120 BPM, 4/4 -> one bar every 2 seconds.
        beats = regular_beats(120, 60.0)
        slots = build_slots(beats, [0.5] * len(beats), 60.0, 2.0, 6.0)
        for slot in slots[:-1]:
            self.assertEqual(slot.anchor, "bar")
            self.assertAlmostEqual(slot.end % 2.0, 0.0)

    def test_loud_passages_get_shorter_slots(self):
        beats = regular_beats(120, 60.0)
        energies = [0.0 if time < 30.0 else 1.0 for time in beats]
        slots = build_slots(beats, energies, 60.0, 2.0, 6.0)
        quiet = [slot.duration for slot in slots if slot.end <= 30.0]
        loud = [slot.duration for slot in slots[:-1] if slot.start >= 30.0]
        self.assertTrue(quiet and loud)
        self.assertGreater(min(quiet), max(loud))

    def test_jittered_bar_just_below_min_slot_is_accepted(self):
        # Bars every ~2 s but every other bar drifts 10 ms early: a loud passage should
        # still snap to the next bar (~1.99 s) instead of skipping to ~4 s.
        beats = [time - 0.01 * ((index // 4) % 2) for index, time in enumerate(regular_beats(120, 30.0))]
        slots = build_slots(beats, [1.0] * len(beats), 30.0, 2.0, 6.0)
        for slot in slots[:-1]:
            self.assertLess(slot.duration, 2.2)

    def test_loud_ending_is_split_instead_of_merged(self):
        beats = regular_beats(120, 40.0)
        energies = [0.0 if time < 20.0 else 0.9 for time in beats]
        slots = build_slots(beats, energies, 40.0, 2.0, 6.0)
        self.assert_covers(slots, 40.0)
        self.assertLess(slots[-1].duration, 3.0)

    def test_falls_back_to_beats_when_no_bar_fits(self):
        # 60 BPM, 4 beats/bar -> bars every 4 s; limits 1-3 s never reach a bar after the first.
        beats = regular_beats(60, 20.0)
        slots = build_slots(beats, [0.5] * len(beats), 20.0, 1.0, 3.0)
        self.assert_covers(slots, 20.0)
        self.assertIn("beat", {slot.anchor for slot in slots})

    def test_no_beats_produces_fixed_free_slots(self):
        slots = build_slots([], [], 20.0, 2.0, 6.0)
        self.assert_covers(slots, 20.0)
        self.assertEqual({slot.anchor for slot in slots[:-1]}, {"free"})
        for slot in slots[:-1]:
            self.assertAlmostEqual(slot.duration, 4.0)
            self.assertEqual(slot.beat_count, 0)

    def test_target_duration_ignores_later_beats(self):
        beats = regular_beats(120, 60.0)
        slots = build_slots(beats, [0.5] * len(beats), 15.0, 2.0, 6.0)
        self.assert_covers(slots, 15.0)

    def test_track_shorter_than_min_slot_is_one_slot(self):
        slots = build_slots([0.0, 0.5], [0.2, 0.8], 1.5, 2.0, 6.0)
        self.assertEqual(len(slots), 1)
        self.assertEqual(slots[0].anchor, "end")
        self.assertAlmostEqual(slots[0].duration, 1.5)

    def test_tail_is_never_shorter_than_min_slot(self):
        for duration in (7.0, 9.5, 13.3, 21.1):
            beats = regular_beats(100, duration)
            slots = build_slots(beats, [0.3] * len(beats), duration, 2.0, 6.0)
            self.assert_covers(slots, duration)
            self.assertGreaterEqual(slots[-1].duration, 2.0 - 1e-9)

    def test_rejects_invalid_limits(self):
        with self.assertRaises(ValueError):
            build_slots([], [], 10.0, 6.0, 2.0)
        with self.assertRaises(ValueError):
            build_slots([1.0], [], 10.0, 2.0, 6.0)


class EnergyTests(unittest.TestCase):
    def test_normalize_flat_signal(self):
        self.assertTrue(np.allclose(normalize(np.array([0.3, 0.3])), [0.5, 0.5]))

    def test_beat_energies_are_normalized_means(self):
        rms = np.array([1.0, 1.0, 3.0, 3.0, 2.0, 2.0])
        energies = beat_energies(rms, np.array([0, 2, 4]))
        self.assertTrue(np.allclose(energies, [0.0, 1.0, 0.5]))


if __name__ == "__main__":
    unittest.main()
