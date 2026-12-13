"""Lightweight checks for the committed hardware outputs on hosts without CAD tools."""

import csv
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from lab.data import ROOT

BENCH = ROOT / "hardware" / "bench"


class ReviewPack(unittest.TestCase):
    def test_blank_commissioning_template(self):
        with (BENCH / "commissioning.csv").open(newline="") as f:
            header, *rows = csv.reader(f)
        self.assertTrue(all(len(row) == len(header) for row in rows))
        checks = {row[0]: dict(zip(header, row, strict=True)) for row in rows}
        self.assertEqual(len(rows), len(checks))
        self.assertEqual(checks["meter shunt resistance"]["unit"], "ohm")
        self.assertEqual(checks["supply loss and switch-off transient"]["unit"], "V")
        for row in checks.values():
            self.assertEqual(row["status"], "OPEN")
            self.assertFalse(row["observed_value"] or row["reviewer"])

    def test_review_files(self):
        for diagram in ["power.svg", "layout.svg"]:
            self.assertEqual(
                ET.parse(BENCH / diagram).getroot().tag,
                "{http://www.w3.org/2000/svg}svg",
            )
        with ZipFile(BENCH / "review-files.zip") as pack:
            self.assertIsNone(pack.testzip())
            for part in (
                "riser.stl",
                "cover.stl",
                "base.stl",
                "base.dxf",
                "pcb/sensor-link.drl",
                "pcb/sensor-link-F_Cu.gtl",
                "pcb/sensor-link-Edge_Cuts.gm1",
            ):
                self.assertGreater(pack.getinfo(part).file_size, 0)
            report = pack.read("pcb/drc.rpt")
            self.assertIn(b"Found 0 DRC violations", report)
            self.assertIn(b"Found 0 unconnected pads", report)
