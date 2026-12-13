import unittest

from src.collect import aggregate, classify, systematic_sample


class TestClassify(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(classify(0), "dead")
        self.assertEqual(classify(None), "dead")
        self.assertEqual(classify(0.01), "zombie")
        self.assertEqual(classify(99.99), "zombie")
        self.assertEqual(classify(100), "alive")
        self.assertEqual(classify(9_999), "alive")
        self.assertEqual(classify(10_000), "thriving")


class TestSample(unittest.TestCase):
    def test_even_spacing_and_cap(self):
        rows = list(range(100))
        s = systematic_sample(rows, 10)
        self.assertEqual(len(s), 10)
        self.assertEqual(s[0], 0)
        self.assertTrue(all(b > a for a, b in zip(s, s[1:])))
        self.assertEqual(systematic_sample([1, 2], 80), [1, 2])


class TestAggregate(unittest.TestCase):
    def test_survival_math(self):
        tokens = [
            {"class": "dead", "graduated": False, "best_fdv_usd": 1000},
            {"class": "zombie", "graduated": False, "best_fdv_usd": 2000},
            {"class": "alive", "graduated": True, "best_fdv_usd": 3000},
            {"class": "thriving", "graduated": False, "best_fdv_usd": None},
        ]
        a = aggregate(tokens)
        self.assertEqual(a["n_sampled"], 4)
        self.assertEqual(a["survival_pct"], 50.0)
        self.assertEqual(a["graduated_among_alive"], 1)
        self.assertEqual(a["median_best_fdv_usd"], 2000)


if __name__ == "__main__":
    unittest.main()
