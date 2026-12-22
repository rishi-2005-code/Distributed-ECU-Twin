import unittest

from lab.bench import check_meta


class RecorderMetadataTests(unittest.TestCase):
    def test_valid(self):
        check_meta(dict(origin="synthetic",mode="idle",asset="M-001",seconds=3,hours=None))
    def test_invalid(self):
        base=dict(origin="serial",mode="rotation",asset="M-001",seconds=3,hours=1)
        for key,value in [("origin","unknown"),("asset","../bad"),("mode","other"),("seconds",2),("hours",-1),("hours",float("nan"))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_meta(dict(base,**{key:value}))
