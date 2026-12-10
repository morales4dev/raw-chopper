import unittest

from clip_extractor.cli import (
    Candidate,
    Detection,
    apply_cooldown,
    clip_window,
    combine_detections,
)


class ClipWindowTests(unittest.TestCase):
    def test_centers_clip_on_event(self):
        self.assertEqual(clip_window(10.0, 4.0, 60.0), (8.0, 12.0))

    def test_clamps_clip_to_start_and_end(self):
        self.assertEqual(clip_window(0.5, 4.0, 20.0), (0.0, 4.0))
        self.assertEqual(clip_window(19.0, 4.0, 20.0), (16.0, 20.0))

    def test_short_video_produces_full_video_window(self):
        self.assertEqual(clip_window(0.5, 4.0, 2.0), (0.0, 2.0))


class DetectionCombinationTests(unittest.TestCase):
    def setUp(self):
        self.opencv = [
            Detection(10.0, "OpenCV", "image change"),
            Detection(30.0, "OpenCV", "brightness change"),
        ]
        self.scenedetect = [
            Detection(10.7, "PySceneDetect", "scene boundary"),
            Detection(45.0, "PySceneDetect", "scene boundary"),
        ]

    def test_detector_modes_return_only_their_own_events(self):
        self.assertEqual(
            [item.timestamp for item in combine_detections("opencv", self.opencv, [], 1.0)],
            [10.0, 30.0],
        )
        self.assertEqual(
            [
                item.timestamp
                for item in combine_detections("pyscenedetect", [], self.scenedetect, 1.0)
            ],
            [10.7, 45.0],
        )

    def test_or_groups_matching_events_and_keeps_unmatched_ones(self):
        combined = combine_detections("or", self.opencv, self.scenedetect, 1.0)
        self.assertEqual([item.timestamp for item in combined], [10.35, 30.0, 45.0])
        self.assertEqual(len(combined[0].criteria), 2)

    def test_and_requires_events_within_tolerance(self):
        combined = combine_detections("and", self.opencv, self.scenedetect, 1.0)
        self.assertEqual([item.timestamp for item in combined], [10.35])

    def test_and_rejects_events_outside_tolerance(self):
        self.assertEqual(
            combine_detections("and", self.opencv, self.scenedetect, 0.5),
            [],
        )


class CooldownTests(unittest.TestCase):
    def test_skips_candidates_inside_cooldown_and_accepts_boundary(self):
        candidates = [
            Candidate(1.0, ("first",)),
            Candidate(5.0, ("too soon",)),
            Candidate(11.0, ("cooldown boundary",)),
        ]
        accepted, skipped = apply_cooldown(candidates, 10.0)
        self.assertEqual([item.timestamp for item in accepted], [1.0, 11.0])
        self.assertEqual(skipped, 1)

    def test_zero_cooldown_keeps_all_candidates(self):
        candidates = [Candidate(1.0, ("first",)), Candidate(1.1, ("second",))]
        accepted, skipped = apply_cooldown(candidates, 0.0)
        self.assertEqual(accepted, candidates)
        self.assertEqual(skipped, 0)


if __name__ == "__main__":
    unittest.main()
