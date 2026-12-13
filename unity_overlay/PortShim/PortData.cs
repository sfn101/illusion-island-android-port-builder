// Where the game's Addressables bundles are on this device. The catalog's bundle paths start with
// {PortShim.PortData.Root} (build_android.py), which Addressables resolves by reflection at load and caches:
//   1. <obb dir>/aa              APK + data folder package (Android/obb/<package>/aa)
//   2. <persistentDataPath>/aa   dev push (scripts/push_device.py)
//   3. Addressables.RuntimePath  bundles inside the APK (single APK) or its split APKs (SAI .apks)
using System.IO;
using UnityEngine;
using UnityEngine.AddressableAssets;

namespace PortShim
{
    public static class PortData
    {
        static string _root;

        public static string Root => _root ??= Find();

        static string Find()
        {
            var obb = Application.platform == RuntimePlatform.Android
                ? $"/storage/emulated/0/Android/obb/{Application.identifier}/aa" : null; // shortcut: primary user's storage; use Context.getObbDir() if a device stores it elsewhere
            var pushed = Path.Combine(Application.persistentDataPath, "aa");
            var root = HasBundles(obb) ? obb : HasBundles(pushed) ? pushed : Addressables.RuntimePath;
            Debug.Log("[PortData] bundles from " + root);
            return root;
        }

        // A folder counts only with bundles in it: a half-finished copy leaves an empty one (black screen).
        static bool HasBundles(string dir) => dir != null && Directory.Exists(dir) &&
            Directory.EnumerateFiles(dir, "*.bundle", SearchOption.AllDirectories).GetEnumerator().MoveNext();
    }
}
