import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import setup_tools as S

PATCH = """# comment lines before the first diff are ignored
diff --git a/x.cs b/x.cs
--- a/x.cs
+++ b/x.cs
@@ -1,3 +1,4 @@
 one
-two
+TWO
+two-b
 three
@@ -5,2 +6,2 @@
 five
-six
+SIX
"""


class PatchTest(unittest.TestCase):
    def apply(self, text):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.cs"
            f.write_bytes(text.encode())
            S.apply_patch(PATCH, Path(d))
            return f.read_bytes().decode()

    def test_applies_and_keeps_crlf(self):
        self.assertEqual(self.apply("one\ntwo\nthree\nfour\nfive\nsix"), "one\nTWO\ntwo-b\nthree\nfour\nfive\nSIX")
        self.assertEqual(self.apply("one\r\ntwo\r\nthree\r\nfour\r\nfive\r\nsix"),
                         "one\r\nTWO\r\ntwo-b\r\nthree\r\nfour\r\nfive\r\nSIX")

    def test_wrong_context_stops(self):
        with self.assertRaises(SystemExit):
            self.apply("one\nchanged\nthree\nfour\nfive\nsix")

    def test_real_patch_parses(self):
        patch = (Path(S.ROOT) / "tools" / "uscsandbox-fixes.patch").read_text(encoding="utf-8")
        self.assertEqual(patch.count("\ndiff --git "), 3)


if __name__ == "__main__":
    unittest.main()
