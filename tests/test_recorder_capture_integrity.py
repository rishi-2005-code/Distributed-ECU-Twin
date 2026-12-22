import binascii
import tempfile
import unittest
from pathlib import Path

from lab.bench import audit, record


def idle_rows():
    for i in range(300):
        p=f"{i*10},{i},0,25,0,0,1000,0,0,0".encode()
        yield p+b","+b"%04X"%binascii.crc_hqx(p,0xFFFF)+b"\n"

class CaptureIntegrityTests(unittest.TestCase):
    def test_audit_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            session=Path(tmp)/"capture"
            meta=dict(origin="synthetic",mode="idle",asset="TEST-001",seconds=3,hours=None)
            report=record(session,meta,idle_rows())
            self.assertTrue(report["accepted"])
            self.assertEqual(audit(session)["metrics"]["samples"],300)
            with (session/"samples.csv").open("ab") as out:
                out.write(b"altered\n")
            with self.assertRaises(ValueError):
                audit(session)
