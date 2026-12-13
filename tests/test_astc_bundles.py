import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import astc_bundles as A


class AstcTest(unittest.TestCase):
    def test_pick_block(self):
        self.assertEqual(A.pick_block(512, 512, 6, 8, 2048), 6)
        self.assertEqual(A.pick_block(2048, 1024, 6, 8, 2048), 8)

    def test_pack_aligns_and_keeps_bytes(self):
        data, offs = A.pack([b"abc", b"", b"defgh"])
        self.assertEqual(offs, [0, 16, 16])
        self.assertEqual(data[0:3], b"abc")
        self.assertEqual(data[16:21], b"defgh")
        self.assertTrue(all(o % A.ALIGN == 0 for o in offs))

    def test_astc_formats_are_unity_2021_values(self):
        self.assertEqual(A.ASTC[6], 50)
        self.assertEqual(A.ASTC[8], 51)


if __name__ == "__main__":
    unittest.main()
