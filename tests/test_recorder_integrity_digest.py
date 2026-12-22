import unittest

from lab.bench import digest


class RecorderDigestTests(unittest.TestCase):
    def test_known_vector(self):
        self.assertEqual(digest(b"abc"),"ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    def test_mutation_changes_digest(self):
        self.assertNotEqual(digest(b"sample"),digest(b"sample\n"))
