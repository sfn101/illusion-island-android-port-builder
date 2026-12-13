import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_android as B


class BuildAndroidTest(unittest.TestCase):
    def test_engine_split(self):
        for n in ("UnityEngine.dll", "UnityEngine.CoreModule.dll", "mscorlib.dll", "System.Xml.dll", "Mono.Security.dll"):
            self.assertTrue(B.is_engine(n), n)
        for n in ("UnityEngine.UI.dll", "Assembly-CSharp.dll", "Unity.InputSystem.dll", "Newtonsoft.Json.dll"):
            self.assertFalse(B.is_engine(n), n)

    def test_patch_catalog(self):
        cat = '{"m_InternalIds": ["{UnityEngine.AddressableAssets.Addressables.RuntimePath}\\\\StandaloneWindows64\\\\a.bundle", "Assets\\\\keep.png"], "m_ExtraDataString": ""}'
        ids = __import__("json").loads(B.patch_catalog(cat, "/dev/aa"))["m_InternalIds"]
        self.assertEqual(ids, ["/dev/aa/StandaloneWindows64/a.bundle", "Assets\\keep.png"])

    def test_patch_catalog_zeroes_crc_keeping_length(self):
        import base64, json
        blob = b"head" + '{"m_Crc":1095171149,"m_Hash":"ab"}'.encode("utf-16-le") + b"tail"
        cat = json.dumps({"m_InternalIds": [], "m_ExtraDataString": base64.b64encode(blob).decode()})
        out = base64.b64decode(json.loads(B.patch_catalog(cat, "/dev/aa"))["m_ExtraDataString"])
        self.assertEqual(len(out), len(blob))
        self.assertEqual(json.loads(out[5:-4].decode("utf-16-le")), {"m_Crc": 0, "m_Hash": "ab"})

    def test_dropped_variant(self):
        self.assertTrue(B.dropped_variant("character-mickey-atlases-uhd_assets_x_1.bundle", ["uhd"]))
        self.assertTrue(B.dropped_variant("spriteatlasesuhd_assets_playerfxuhd_2.bundle", ["uhd"]))
        self.assertFalse(B.dropped_variant("character-mickey-atlases-fhd_assets_x_1.bundle", ["uhd"]))
        self.assertFalse(B.dropped_variant("level_assets_uhd_3.bundle", ["uhd"]))  # only the group name counts

    def test_keep_bank(self):
        en, both = ["English(en)"], ["English(en)", "French(fr)"]
        self.assertTrue(B.keep_bank(Path("Init.bnk"), en))
        self.assertTrue(B.keep_bank(Path("English(en)/VO.wem"), en))
        self.assertFalse(B.keep_bank(Path("French(fr)/VO.wem"), en))
        self.assertTrue(B.keep_bank(Path("French(fr)/VO.wem"), both))
        self.assertFalse(B.keep_bank(Path("German(de)/VO.wem"), both))
        self.assertFalse(B.keep_bank(Path("Init.txt"), en))

    def test_voice_list(self):
        self.assertEqual(B.voice_list("English(en)"), ["English(en)"])
        self.assertEqual(B.voice_list("English(en), French(fr)"), ["English(en)", "French(fr)"])
        self.assertEqual(B.voice_list(["German(de)"]), ["German(de)"])

    def test_is_wwise(self):
        self.assertTrue(B.is_wwise("AK.Wwise.Unity.API.dll") and B.is_wwise("Ak.Wwise.Api.WAAPI.dll"))
        self.assertFalse(B.is_wwise("Dlala.Tomes.Audio.Management.dll"))

    def test_video_cmd_scales_to_profile_height(self):
        prof = B.load_profile(None, "1280x720")
        cmd = B.video_cmd(Path("a.mp4"), Path("b.mp4"), prof)
        self.assertIn("scale=-2:'min(ih,720)'", cmd)
        self.assertIn("libx265", cmd)
        self.assertEqual(B.load_profile(None, None)["target_resolution"], [960, 544])

    def test_link_xml(self):
        x = B.link_xml(["Assembly-CSharp"])
        self.assertIn('<assembly fullname="Assembly-CSharp" preserve="all"/>', x)
        self.assertNotIn("GAME_ASSEMBLIES", x)


class DiagnosticsTest(unittest.TestCase):
    def test_diagnostic_files_exist(self):
        # --no-diagnostics leaves these out by name: a rename would silently ship them
        shim = B.ROOT / "unity_overlay" / "PortShim"
        for name in B.DIAGNOSTICS:
            self.assertTrue((shim / name).exists(), name)


class AppInfoTest(unittest.TestCase):
    def test_app_info(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "Game_Data"; data.mkdir()
            (data / "app.info").write_text("Disney\nDisney Illusion Island", encoding="utf-8")
            self.assertEqual(B.app_info(Path(d)), ("Disney", "Disney Illusion Island"))



class ResolutionTest(unittest.TestCase):
    def test_presets(self):
        self.assertEqual(B.load_profile(None, "HD")["target_resolution"], [1280, 720])
        self.assertEqual(B.load_profile(None, "1920x1080")["target_resolution"], [1920, 1080])
        self.assertEqual(B.load_profile(None, None)["target_resolution"], [960, 544])


class BuiltinSaveTest(unittest.TestCase):
    SLOT, EMPTY, PROG = b'{"hasData":true,"x":1}', b'{"hasData":false}', b' {"p":1}\n'

    def test_folder_first_complete_slot_and_letter(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "Slot_0").write_bytes(self.EMPTY); (d / "Progression_0").write_bytes(self.PROG)
            (d / "Slot_1").write_bytes(self.SLOT); (d / "Progression_1").write_bytes(self.PROG)
            (d / "MapFog_1").write_bytes(b"fog")
            self.assertEqual(B.builtin_save(d), {"Slot": self.SLOT, "Progression": self.PROG, "MapFog": b"fog"})
            self.assertEqual(B.builtin_save(d, "b")["Slot"], self.SLOT)
            with self.assertRaises(SystemExit):
                B.builtin_save(d, "A")  # slot A has no save

    def test_exported_zip(self):
        import tempfile, zipfile
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "Game - Slot C - 2026.zip"
            with zipfile.ZipFile(z, "w") as w:
                w.writestr("Slot_2", self.SLOT); w.writestr("Progression_2", self.PROG)
            self.assertEqual(B.builtin_save(z), {"Slot": self.SLOT, "Progression": self.PROG})


if __name__ == "__main__":
    unittest.main()
