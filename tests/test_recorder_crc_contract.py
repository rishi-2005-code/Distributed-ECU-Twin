import binascii
import unittest

from lab.bench import decode


def frame(payload):
    return payload + b"," + b"%04X" % binascii.crc_hqx(payload,0xffff) + b"\n"

class RecorderContract(unittest.TestCase):
    def test_valid_sample(self):
        payload = b"10,1,60,25,0,0,1000,5,0.1,0"
        self.assertEqual(decode(frame(payload))[0], payload)

    def test_bad_checksum(self):
        with self.assertRaises(ValueError):
            decode(b"10,1,60,25,0,0,1000,5,0.1,0,XXXX\n")

    def test_flagged_sample(self):
        with self.assertRaises(ValueError):
            decode(frame(b"10,1,60,25,0,0,1000,5,0.1,1"))

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            decode(frame(b"10,1,60,25,0,0,1000,7,0.1,0"))
