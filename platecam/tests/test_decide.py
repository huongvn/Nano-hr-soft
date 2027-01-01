"""When a plate is accepted (specs/008-plate-accuracy, R1 and R5)."""

from types import SimpleNamespace

from django.test import SimpleTestCase

from platecam.decide import combine, distance, judge_photo, lowest_share

GOOD, OTHER = "59T160811", "51K38796"


def way(plate, confidence=0.9):
    return SimpleNamespace(plate_key=plate, confidence=confidence)


def both(plate, second=None, confidence=0.9):
    return [way(plate, confidence), way(plate if second is None else second, 0.8)]


class PhotoTests(SimpleTestCase):
    def reasons(self, *readings):
        return judge_photo(readings, 0.7).reasons

    def test_sure_only_when_both_read_the_same(self):
        self.assertTrue(judge_photo(both(GOOD), 0.7).sure)
        self.assertEqual(self.reasons(way(GOOD), way("59T160817")), ["differ"])
        self.assertEqual(self.reasons(way(GOOD), way("", 0)), ["differ"])
        self.assertEqual(self.reasons(way(GOOD)), ["single"])

    def test_the_surer_of_the_two_must_reach_the_limit(self):
        self.assertTrue(judge_photo([way(GOOD, 0.5), way(GOOD, 0.7)], 0.7).sure)
        self.assertEqual(self.reasons(way(GOOD, 0.5), way(GOOD, 0.6)), ["low"])
        self.assertEqual(self.reasons(way(GOOD, 0.5)), ["single", "low"])

    def test_shows_the_likelier_plate(self):
        verdict = judge_photo([way(GOOD, 0.5), way(OTHER, 0.6)], 0.7)
        self.assertEqual(verdict.best.plate_key, OTHER)
        self.assertIsNone(judge_photo([way("", 0), way("", 0)], 0.7))


class CombineTests(SimpleTestCase):
    def decide(self, *photos):
        return combine(dict(enumerate(photos, 1)), 0.7)

    def check(self, photos, plate, accepted, photo, reasons=()):
        decision = self.decide(*photos)
        self.assertEqual(
            (decision.best.plate_key, decision.accepted, decision.photo),
            (plate, accepted, photo),
        )
        self.assertEqual(decision.reasons, list(reasons))
        return decision

    def test_one_photo_is_judged_by_itself(self):
        self.assertFalse(self.check([both(GOOD)], GOOD, True, 1).final)
        self.check([both(GOOD, "59T160817")], GOOD, False, 1, ["differ"])
        self.assertIsNone(self.decide(both("", confidence=0)))

    def test_two_sure_photos_end_the_reading(self):
        self.assertTrue(self.check([both(GOOD), both(GOOD)], GOOD, True, 1).final)

    def test_glare_in_the_first_photo_is_repaired_by_the_next(self):
        glare = both("59T160817", "59T160871", 0.6)
        self.check([glare, both(GOOD)], GOOD, False, 2, ["photos", "differ"])
        self.check([glare, both(GOOD), both(GOOD)], GOOD, True, 2)

    def test_a_later_photo_without_a_plate_does_not_count(self):
        self.check([both(GOOD), both("", confidence=0)], GOOD, True, 1)

    def test_a_plate_missing_from_the_first_photo_is_not_accepted(self):
        nothing = both("", confidence=0)
        self.check([nothing, both(OTHER), both(OTHER)], OTHER, False, 2, ["vehicles"])

    def test_the_best_photo_is_the_surest_of_that_plate(self):
        self.check(
            [both(GOOD, confidence=0.8), both(GOOD, confidence=0.95)], GOOD, True, 2
        )

    def test_the_next_vehicle_never_gets_accepted(self):
        for photos in (
            [both(GOOD), both(OTHER)],
            [both(GOOD), both(OTHER), both(OTHER)],
            # One character apart, but both photos are sure: two vehicles all the same.
            [both(GOOD), both("59T160812")],
        ):
            with self.subTest(photos=photos):
                self.check(photos, GOOD, False, 1, ["vehicles"])
        unsure = both(GOOD, "59T160817")
        self.check(
            [unsure, both(OTHER), both(OTHER)], GOOD, False, 1, ["vehicles", "differ"]
        )

    def test_one_way_of_reading_is_never_accepted(self):
        self.check([[way(GOOD)]] * 3, GOOD, False, 1, ["single"])


class NumberTests(SimpleTestCase):
    def test_distance(self):
        for one, two, expected in (
            (GOOD, GOOD, 0),
            ("30A1", "30A2", 1),
            ("30A1", "30A12", 1),
            ("30A12", "3A12", 1),
            ("30A1", "03A1", 2),
            ("", "30A", 3),
        ):
            self.assertEqual(distance(one, two), expected, (one, two))

    def test_lowest_share(self):
        self.assertIsNone(lowest_share(0, 0))
        self.assertAlmostEqual(lowest_share(285, 287), 0.975, places=3)
        self.assertAlmostEqual(lowest_share(990, 1000), 0.982, places=3)
        self.assertGreaterEqual(lowest_share(0, 5), 0)
