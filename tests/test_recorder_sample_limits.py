import binascii
import unittest

from lab.bench import decode


def frame(payload):
    return payload+b","+ (b"%04X" % binascii.crc_hqx(payload,0xFFFF))+b"\n"

class SampleLimitsTests(unittest.TestCase):
    def test_out_of_range(self):
        for rpm in (b"901",b"-1",b"nan"):
            with self.subTest(rpm=rpm), self.assertRaises(ValueError):
                decode(frame(b"0,1,"+rpm+b",25,0,0,1000,0,0,0"))
    def test_maximum_sequence(self):
        _,r=decode(frame(b"0,4294967295,0,25,0,0,1000,0,0,0"))
        self.assertEqual(r[1],4294967295)
