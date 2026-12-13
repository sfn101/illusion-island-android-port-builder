import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import extract_and_prepare as E


class ExtractTest(unittest.TestCase):
    def test_scan_and_log(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "ExportedProject"
            (p / "Assets" / "Shader").mkdir(parents=True)
            (p / "Assets" / "Shader" / "Dummy.shader").write_text('Shader "X" { SubShader { Pass { } } }')
            (p / "Assets" / "Shader" / "Real.shader").write_text('Shader "Y" { SubShader { Pass { HLSLPROGRAM ENDHLSL } } }')
            r = E.scan(p)
            self.assertEqual(r["dummy_shaders"], ["Shader/Dummy.shader"])
            self.assertFalse(r["has_manifest"])
            log = Path(t) / "ar.log"
            log.write_text("ExportProgress : Exporting 'Rope Drop Fail'\nImport [Error] : bad\nExport [Warning] : meh\n")
            self.assertEqual(len(E.log_problems(log)), 2)
            self.assertIn("bad", E.to_markdown(r | {"problems": E.log_problems(log), "seconds": 1}))


if __name__ == "__main__":
    unittest.main()
