import json, struct, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_pc_build as A


class AuditTest(unittest.TestCase):
    def test_fake_install(self):
        with tempfile.TemporaryDirectory() as t:
            g = Path(t)
            d = g / "Fake_Data"
            (d / "Managed").mkdir(parents=True)
            (d / "Managed" / "Assembly-CSharp.dll").write_bytes(b"")
            (d / "Plugins" / "x86_64").mkdir(parents=True)
            (d / "Plugins" / "x86_64" / "steam_api64.dll").write_bytes(b"x")
            (d / "Plugins" / "x86_64" / "mystery.dll").write_bytes(b"x")
            (d / "globalgamemanagers").write_bytes(b"\0" * 48 + b"2021.3.44f1\0")
            banks = d / "StreamingAssets" / "Audio" / "GeneratedSoundBanks" / "Windows"
            banks.mkdir(parents=True)
            (banks / "Init.bnk").write_bytes(b"BKHD" + struct.pack("<II", 24, 140))
            aa = d / "StreamingAssets" / "aa" / "StandaloneWindows64"
            aa.mkdir(parents=True)
            (aa / "x-uhd_assets_a.bundle").write_bytes(b"x")
            (aa.parent / "settings.json").write_text(json.dumps({"m_buildTarget": "StandaloneWindows64", "m_AddressablesVersion": "1.19.19"}))
            r = A.audit(g)
            self.assertEqual(r["unity_version"], "2021.3.44f1")
            self.assertEqual(r["scripting_backend"], "Mono")
            self.assertEqual(r["wwise"]["sdk_line"], ["2021.1"])
            self.assertEqual(r["addressables"]["variant_counts"], {"uhd": 1})
            self.assertTrue(any(p["action"].startswith("REVIEW") for p in r["plugins"]))
            self.assertTrue(any("rebuilt for Android" in w for w in r["warnings"]))
            self.assertIn("2021.3.44f1", A.to_markdown(r))


if __name__ == "__main__":
    unittest.main()
