import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    import compile_shaders as C
except ImportError:  # UnityPy lives in out/venv
    C = None


@unittest.skipIf(C is None, "run with out/venv/Scripts/python")
class CompileShadersTest(unittest.TestCase):
    def test_keyword_sets(self):
        sp = lambda *k: {"m_KeywordIndices": list(k)}
        tree = {"m_ParsedForm": {"m_KeywordNames": ["A", "B"], "m_SubShaders": [{"m_Passes": [
            {"progVertex": {"m_PlayerSubPrograms": [[], [sp(), sp(1, 0)]]},
             "progFragment": {"m_PlayerSubPrograms": [[sp(1)]]}}]}]}}
        self.assertEqual(C.keyword_sets(tree), {(), ("A", "B"), ("B",)})

    def test_full_precision(self):
        self.assertEqual(C.full_precision("fixed4 c; half d; half2x2 m; half4(x); _HalfSize; halfway"),
                         "float4 c; float d; float2x2 m; float4(x); _HalfSize; halfway")

    def test_log_errors(self):
        log = "Shader error in 'Tomes/X': undeclared identifier 'foo' at line 3 (on gles3)\n" \
              "[ShaderCompileStage] MISSING shader 'Tomes/Y'\n"
        e = C.log_errors(log)
        self.assertIn("undeclared", e["Tomes/X"][0])
        self.assertEqual(e["Tomes/Y"], ["missing"])


if __name__ == "__main__":
    unittest.main()
