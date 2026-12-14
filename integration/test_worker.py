import unittest

from fastapi.testclient import TestClient

from deployment.neuro_worker import app, slots


class Worker(unittest.TestCase):
    def test_study(self):
        with TestClient(app) as c:
            self.assertEqual(c.get("/health").json(), {"scope": "simulation"})
            self.assertEqual(c.post("/study", json={}).json()["risk"]["nominal"], 688)
            for body in (
                {"device": "test"},
                {"mask": False},
                {"inflow": -1},
                {"duration": 1440},
            ):
                self.assertEqual(c.post("/study", json=body).status_code, 422)
            with slots, slots:
                self.assertEqual(c.post("/study", json={}).status_code, 429)
            self.assertEqual(c.post("/control", json={}).status_code, 404)
