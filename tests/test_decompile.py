import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import decompile_shaders as D


class DecompileTest(unittest.TestCase):
    def test_grade_and_origin(self):
        self.assertEqual(D.grade(""), "failed")
        self.assertEqual(D.grade("Shader {}"), "no_program")
        self.assertEqual(D.grade("HLSLPROGRAM x ENDHLSL"), "ok")
        self.assertEqual(D.grade("HLSLPROGRAM // unsupported op ENDHLSL"), "needs_review")
        self.assertEqual(D.origin("Hidden/Universal Render Pipeline/Blit"), "unity")
        self.assertEqual(D.origin("Tomes/Actor"), "game")


if __name__ == "__main__":
    unittest.main()
