import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import devpanel as D


class DevPanelTest(unittest.TestCase):
    def test_parse_item(self):
        line = "12-10 15:49:01.123 I/Unity   ( 3369): [PortCmd] item 4242|WarpPoint|Farmlands/Base Camp|WarpPlayersToPosition|\n"
        self.assertEqual(D.parse_item(line), ("4242", "WarpPoint", "Farmlands/Base Camp", "WarpPlayersToPosition", ""))
        self.assertEqual(line[19], "I")  # level column the log colouring reads
        self.assertIsNone(D.parse_item("12-10 15:49:01.123 I/Unity   ( 3369): [PortCmd] ok"))


class PickDeviceTest(unittest.TestCase):
    def pick(self, listing):
        from unittest import mock
        out = "List of devices attached\n" + "".join(f"{s}\t{st}\n" for s, st in listing)
        with mock.patch.object(D.subprocess, "run", return_value=mock.Mock(stdout=out)):
            return D.pick_device("adb")

    def test_choice(self):
        self.assertEqual(self.pick([("R5CT", "device"), (D.MUMU, "device")]), D.MUMU)  # MuMu wins
        self.assertEqual(self.pick([("192.168.1.20:41234", "device")]), "192.168.1.20:41234")  # the only one
        self.assertEqual(self.pick([("R5CT", "unauthorized")]), D.MUMU)  # not usable -> default
        self.assertEqual(self.pick([("a", "device"), ("b", "device")]), D.MUMU)  # ambiguous -> default


class ParsePosTest(unittest.TestCase):
    def test_parse_pos(self):
        line = "12-10 15:49:01.123 I/Unity   ( 3369): [PortCmd] pos 118.69 -39.62 BT FL - Surface Exit To Canopy\n"
        self.assertEqual(D.parse_pos(line), (118.69, -39.62, "BT FL - Surface Exit To Canopy"))
        self.assertIsNone(D.parse_pos("[PortCmd] pos error: no player in a level"))


class FilterTest(unittest.TestCase):
    def test_shown(self):
        from devpanel import Panel
        err = "12-10 18:07:34.142 E/Unity   ( 5228): Shader error\n"
        info = "12-10 18:07:34.142 I/Unity   ( 5228): hello\n"
        self.assertTrue(Panel.shown(err, "", True))
        self.assertFalse(Panel.shown(info, "", True))
        self.assertFalse(Panel.shown("short\n", "", True))
        self.assertTrue(Panel.shown(info, "hel", False))
        self.assertFalse(Panel.shown(err, "hel", False))
        self.assertEqual(Panel.tag(err), "E")


class SafeTest(unittest.TestCase):
    def test_is_safe(self):
        self.assertTrue(D.is_safe("CheatManager", "RevealEntireMap"))
        self.assertTrue(D.is_safe("FullscreenItemNotification", "Show"))
        self.assertFalse(D.is_safe("FullscreenItemNotification", "KillSequence"))
        self.assertFalse(D.is_safe("WorldStreamingManager", "UnloadChunk"))
        self.assertFalse(D.is_safe("SomeNewOwner", "Anything"))
