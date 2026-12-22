import random
import unittest
from photonpilot_worker.optimizer import suggest,suggest_vectors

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


    def test_vector_local_refinement_is_deterministic_and_new(self):
        bounds=[(0.,1.),(0.,1.)]
        h=[{"x":[.43,.57],"score":.9,"physics_ok":True},
           {"x":[.4,.6],"score":.5,"physics_ok":True},
           {"x":[.45,.58],"score":99.,"physics_ok":False}]
        args=(h,4,bounds,21)
        kw={"local_center":[.43,.57],"local_radius":.035}
        a=suggest_vectors(*args,**kw)
        self.assertEqual(a,suggest_vectors(*args,**kw))
        self.assertTrue(a)
        for p in a:
            self.assertTrue(all(abs(c-x)<=.035+1e-6 for c,x in zip(kw["local_center"],p["x"])))
            self.assertNotIn(p["x"],[z["x"] for z in h])
        self.assertTrue(any(any(abs(v*20-round(v*20))>1e-5 for v in p["x"]) for p in a))
