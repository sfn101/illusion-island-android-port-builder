import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import push_device as P


class PlanTest(unittest.TestCase):
    def test_plan(self):
        local = {"a": "1", "b": "2", "c": "3"}
        pushed = {"a": "1", "b": "old", "gone": "9"}
        self.assertEqual(P.plan(local, pushed), (["b", "c"], ["gone"]))
        self.assertEqual(P.plan(local, local), ([], []))

    def test_device_state(self):
        pushed = {"a": "1", "gone_from_device": "2", "port.apk": "x"}
        state = P.device_state(pushed, ["a", "leftover"])
        self.assertEqual(state, {"a": "1", "leftover": "?"})
        self.assertEqual(P.plan({"a": "1", "gone_from_device": "2"}, state), (["gone_from_device"], ["leftover"]))
        self.assertEqual(P.quote("x'y"), "'x'\\''y'")

    def test_manifest_per_device(self):
        b = Path("out/build")
        self.assertEqual(P.manifest_path(b, "8d5e7f39:42").name, "device_manifest_8d5e7f39_42.json")
        self.assertNotEqual(P.manifest_path(b, "127.0.0.1:16448"), P.manifest_path(b, "192.168.1.20:45341"))


if __name__ == "__main__":
    unittest.main()
