import unittest

from sensor_time_audit import audit


class TimeAuditTests(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(audit([0,2,4],2)["large_gaps"],0)
    def test_clock_reset(self):
        result = audit([10,11,0,0,9],3)
        self.assertEqual((result["backward"],result["duplicates"],result["large_gaps"]),(1,1,1))
    def test_single(self):
        self.assertEqual(audit([5],1)["max_forward_gap"],0)
    def test_invalid(self):
        for times,gap in (([],1),([0,float("inf")],1),([0],0)):
            with self.assertRaises(ValueError):
                audit(times,gap)

if __name__ == "__main__":
    unittest.main()
