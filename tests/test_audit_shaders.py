import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_shaders as A

BROKEN = """            fout frag(v2f inp)
            {
                fout o;
                float4 tmp0 = 0;
                float4 tmp1 = 0;
                tmp1.x = tmp0.w - 0.01;
                o.sv_target = tmp1;
                return o;
            }
"""
FIXED = BROKEN.replace("                tmp1.x = tmp0.w", "                tmp0 = tex2D(_MainTex, inp.texcoord.xy);\n                tmp1.x = tmp0.w")


class AuditShadersTest(unittest.TestCase):
    def test_flags_read_of_unset_temp(self):
        self.assertEqual([t for _, t in A.audit(BROKEN)], ["tmp0"])

    def test_clean_when_sampled_first(self):
        self.assertEqual(A.audit(FIXED), [])


class UnfedInputsTest(unittest.TestCase):
    def test_flags_fragment_input_never_written(self):
        src = "v2f vert(appdata v)\n{\n o.texcoord5 = tmp0;\n return o;\n}\nfout frag(v2f inp)\n{\n o.sv_target = inp.texcoord1.xyzz;\n return o;\n}\n"
        self.assertEqual(A.unfed_inputs(src), {"texcoord1"})
