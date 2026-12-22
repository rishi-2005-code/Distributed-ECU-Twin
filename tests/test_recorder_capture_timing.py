import binascii
import unittest

from lab.bench import inspect


class CaptureTimingTests(unittest.TestCase):
    def test_sequence_gap(self):
        rows=[]
        for i in range(300):
            seq=i+(i>=150)
            p=f"{i*10},{seq},0,25,0,0,1000,0,0,0".encode()
            rows.append(p+b","+b"%04X"%binascii.crc_hqx(p,0xFFFF)+b"\n")
        meta=dict(origin="synthetic",mode="idle",asset="TEST-001",seconds=3,hours=None)
        with self.assertRaisesRegex(ValueError,"Sequence discontinuity"):
            inspect(b"".join(rows),meta)
