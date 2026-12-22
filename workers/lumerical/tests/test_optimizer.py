import random
import unittest
from photonpilot_worker.optimizer import suggest

class OptimizerTest(unittest.TestCase):
    def test_three_rounds_outperform_seeded_random_on_fixture(self):
        objective=lambda x: 12.-70*(x-2.31)**2
        h=[dict(width_um=x,score=objective(x),physics_status="screened") for x in [1.3,1.95]]
        h.append(dict(width_um=2.8,score=999.,physics_status="physically_invalid"))
        seed=42; rng=random.Random(seed)
        random_best=max([h[0]["score"],h[1]["score"]]+[objective(rng.uniform(.8,3)) for _ in range(3)])
        for _ in range(3):
            out=suggest(h,1,seed=seed)
            self.assertEqual(out,suggest(h,1,seed=seed))
            self.assertEqual(out["invalid_excluded"],1)
            proposed=out["candidates"][0]
            x=proposed["widths_um"][0]
            self.assertNotEqual(x,2.8)
            self.assertGreater(proposed["uncertainty"],0)
            h.append(dict(width_um=x,score=objective(x),physics_status="screened"))
        self.assertGreater(max(r["score"] for r in h if r["physics_status"]=="screened"),random_best)
    def test_stratification_and_policy(self):
        out=suggest([],4)
        self.assertEqual(out["strategy"],"latin_hypercube")
        self.assertEqual(len(out["candidates"]),4)
        with self.assertRaises(ValueError):suggest([{"width_um":2,"wavelength_nm":1550}],1)
        with self.assertRaises(ValueError):suggest([],33)

