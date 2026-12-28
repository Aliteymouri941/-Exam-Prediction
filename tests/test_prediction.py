import itertools
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
from prediction import predict_user


class PredictionTests(unittest.TestCase):
    def test_discussed_example(self):
        result = predict_user([.3, .6, .5, .8], [1, 5, 2, 2], 50)
        self.assertAlmostEqual(result["expected_score"], 59)
        self.assertAlmostEqual(result["pass_probability"], .82692672)
        self.assertEqual(result["minimum_correct"], 5)

    def test_matches_enumeration_of_all_answer_patterns(self):
        probabilities = [.2, .2, .7, .9]
        expected = np.zeros(5)
        for answers in itertools.product((0, 1), repeat=4):
            likelihood = 1.0
            for answer, p in zip(answers, probabilities):
                likelihood *= p if answer else 1-p
            expected[sum(answers)] += likelihood
        result = predict_user([.2, .7, .9], [2, 1, 1], 60)
        np.testing.assert_allclose(result["distribution"], expected)
        self.assertEqual(result["minimum_correct"], 3)
        self.assertAlmostEqual(result["pass_probability"], expected[3:].sum())

    def test_no_history_zero_probability_and_threshold_edges(self):
        self.assertEqual(predict_user([0], [10], 50)["pass_probability"], 0)
        self.assertEqual(predict_user([0], [10], 0)["pass_probability"], 1)
        self.assertEqual(predict_user([1], [10], 100)["pass_probability"], 1)
        self.assertEqual(predict_user([.5], [2], 100)["pass_probability"], .25)

    def test_zero_question_levels_have_no_effect(self):
        result = predict_user([0, .6], [0, 2], 50)
        self.assertAlmostEqual(result["pass_probability"], .84)

    def test_empty_exam_rejected(self):
        with self.assertRaises(ValueError):
            predict_user([.5], [0], 50)

    def test_probability_mass_and_mean_for_large_exam(self):
        result = predict_user([0, .01, .99, 1], [100]*4, 50)
        self.assertAlmostEqual(result["distribution"].sum(), 1)
        self.assertTrue((result["distribution"] >= 0).all())
        self.assertAlmostEqual(np.dot(np.arange(401), result["distribution"]), 200)


if __name__ == "__main__":
    unittest.main()
