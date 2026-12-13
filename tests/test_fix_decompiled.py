import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fix_decompiled as F

SRC = """Pass {
    CGPROGRAM
    #if A
    float4 unity_OrthoParams; // 1
    // CBUFFER_START(UnityPerMaterial) // 2
        // float4 _MainTex_ST; // 0
    // CBUFFER_END
    float4 _Skew; // vertex
    v2f vert(appdata v)
    {
        float4 tmp0;
        return o;
    }
    #endif
    #if A && B
    float4 _Skew; // pixel chain, different condition
    #endif
    ENDCG
}"""


class FixTest(unittest.TestCase):
    def test_fix(self):
        out = F.fix_text(SRC, {"unity_OrthoParams"})
        self.assertIn("// removed builtin: float4 unity_OrthoParams;", out)
        self.assertIn("float4 _MainTex_ST; // 0", out.replace("// float4 _MainTex_ST", "x"))  # uncommented
        self.assertIn("// CBUFFER_START", out)  # cbuffer markers stay commented
        self.assertEqual(out.count("#ifndef USCS_DECL__Skew"), 2)  # both guarded, so only the first is compiled
        self.assertIn("float4 tmp0 = 0;", out)
        self.assertNotIn("USCS_DECL_tmp0", out)  # locals inside functions untouched


if __name__ == "__main__":
    unittest.main()


class FixPackedTest(unittest.TestCase):
    def test_splits_packed_register(self):
        src = """            struct v2f
            {
                float4 position : SV_POSITION;
                float3 texcoord1 : TEXCOORD1;
                float texcoord5 : TEXCOORD5;
            };
            v2f vert(appdata v)
            {
                v2f o;
                o.texcoord5 = tmp0;
                return o;
            }
"""
        self.assertIn("o.texcoord1 = tmp0.xyz; o.texcoord5 = tmp0.w;", F.fix_packed(src))
        ok = src.replace("o.texcoord5 = tmp0;", "o.texcoord1 = tmp0.xyz;\n                o.texcoord5 = tmp0.w;")
        self.assertEqual(F.fix_packed(ok), ok)


class DropEmptySubshadersTest(unittest.TestCase):
    def test_drops_codeless_subshader(self):
        src = 'Shader "X" {\n    SubShader {\n        Pass {\n        }\n    }\n    SubShader {\n        Pass {\n            CGPROGRAM\n            ENDCG\n        }\n    }\n}\n'
        out = F.drop_empty_subshaders(src)
        self.assertEqual(out.count("SubShader {"), 1)
        self.assertIn("CGPROGRAM", out)

    def test_keeps_shader_without_any_code(self):
        src = 'Shader "X" {\n    SubShader {\n        Pass {\n        }\n    }\n}\n'
        self.assertEqual(F.drop_empty_subshaders(src), src)


class DropUnreadOutputsTest(unittest.TestCase):
    def test_drops_varying_no_fragment_reads(self):
        src = """            CGPROGRAM
            struct appdata
            {
                float2 texcoord : TEXCOORD;
            };
            struct v2f
            {
                float4 position : SV_POSITION;
                float2 texcoord : TEXCOORD;
                float3 texcoord1 : TEXCOORD1;
            };
            v2f vert(appdata v)
            {
                v2f o;
                o.texcoord.xy = v.texcoord.xy;
                o.texcoord1 = tmp0.xyz;
                return o;
            }
            fout frag(v2f inp)
            {
                o.sv_target = inp.texcoord1.xyzz;
                return o;
            }
            ENDCG
"""
        out = F.drop_unread_outputs(src)
        self.assertNotIn("o.texcoord.xy", out)
        self.assertIn("float2 texcoord : TEXCOORD;", out)  # appdata input kept
        self.assertEqual(out.count("texcoord : TEXCOORD"), 1)
        self.assertIn("o.texcoord1 = tmp0.xyz;", out)
