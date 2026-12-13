// Batchmode entry points for the data-swap port.
//   BuildHost: build an Android IL2CPP player whose code is the game's own managed assemblies (Assets/Plugins/Game).
//   Its libil2cpp.so + global-metadata.dat are then paired with the game's retargeted data by scripts/build_android.py.
// Env: PORT_APK_OUT (apk path), PORT_ARCHS ("ARM64" or "ARM64,X86_64").
using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;

public static class PortBuildPipeline
{
    public static void BuildHost()
    {
        var apk = Environment.GetEnvironmentVariable("PORT_APK_OUT") ?? "Build/host.apk";
        var archs = (Environment.GetEnvironmentVariable("PORT_ARCHS") ?? "ARM64").Split(',')
            .Select(a => (AndroidArchitecture)Enum.Parse(typeof(AndroidArchitecture), a.Trim()))
            .Aggregate(AndroidArchitecture.None, (x, y) => x | y);

        PlayerSettings.SetScriptingBackend(BuildTargetGroup.Android, ScriptingImplementation.IL2CPP);
        PlayerSettings.SetApiCompatibilityLevel(BuildTargetGroup.Android, ApiCompatibilityLevel.NET_4_6);
        PlayerSettings.SetManagedStrippingLevel(BuildTargetGroup.Android, ManagedStrippingLevel.Minimal);
        // The host's only scene is empty, so engine stripping can't see the components the game's levels use
        // (e.g. class IDs 251/330 failed to load). Keep every engine class.
        // shortcut: larger libunity.so, upgrade by feeding the game's class list to stripping if APK size matters.
        PlayerSettings.stripEngineCode = false;
        // Wwise integration source (Assets/Wwise): the game uses its Timeline tracks; the timeline package arrives as a
        // precompiled DLL here, so the asmdef versionDefine that normally sets this never fires.
        PlayerSettings.SetScriptingDefineSymbolsForGroup(BuildTargetGroup.Android, "AK_ENABLE_TIMELINE");
        PlayerSettings.Android.targetArchitectures = archs;
        PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.Android, false);
        PlayerSettings.SetGraphicsAPIs(BuildTarget.Android, new[] { GraphicsDeviceType.OpenGLES3 }); // Mali-G52: GLES only
        PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel31;
        PlayerSettings.Android.targetSdkVersion = (AndroidSdkVersions)33; // lowest platform in Unity's bundled SDK; minSdk 31 keeps Android 12 support
        PlayerSettings.SetApplicationIdentifier(BuildTargetGroup.Android, "local.port.illusionisland");
        // The game's own names from its app.info (build_android.py); the company must match for persistentDataPath.
        PlayerSettings.productName = Environment.GetEnvironmentVariable("PORT_PRODUCT") ?? "Disney Illusion Island";
        PlayerSettings.companyName = Environment.GetEnvironmentVariable("PORT_COMPANY") ?? "Disney";
        // The game's version (port.py PORT_VERSION, e.g. 1.3.1) -> versionName 1.3.1, versionCode 10301: a newer game installs over an older one.
        var ver = Environment.GetEnvironmentVariable("PORT_VERSION") ?? "1.0";
        PlayerSettings.bundleVersion = ver;
        var vp = (ver + ".0.0").Split('.');
        PlayerSettings.Android.bundleVersionCode = int.Parse(vp[0]) * 10000 + int.Parse(vp[1]) * 100 + int.Parse(vp[2]);
        PlayerSettings.defaultInterfaceOrientation = UIOrientation.LandscapeLeft;
        PlayerSettings.Android.forceSDCardPermission = false;
        const string icon = "Assets/PortIcon.png"; // the game's own icon, extracted by build_android.py
        if (File.Exists(icon))
        {
            var ti = (TextureImporter)AssetImporter.GetAtPath(icon);
            ti.textureCompression = TextureImporterCompression.Uncompressed;
            ti.SaveAndReimport();
            PlayerSettings.SetIconsForTargetGroup(BuildTargetGroup.Unknown, new[] { AssetDatabase.LoadAssetAtPath<Texture2D>(icon) });
        }

        // The game's unity_builtin_extra only has D3D11 shaders. Always-including the same built-ins makes this
        // player's unity_builtin_extra carry GLES3 versions under the same fixed path IDs; it replaces the game's.
        if (File.Exists("Assets/always_included_shaders.txt"))
        {
            var gs = new SerializedObject(AssetDatabase.LoadAllAssetsAtPath("ProjectSettings/GraphicsSettings.asset")[0]);
            var list = gs.FindProperty("m_AlwaysIncludedShaders");
            list.ClearArray();
            foreach (var name in File.ReadAllLines("Assets/always_included_shaders.txt").Where(l => l.Length > 0))
            {
                var sh = Shader.Find(name);
                if (sh == null) { Debug.LogWarning($"[PortBuildPipeline] built-in shader not found: {name}"); continue; }
                list.InsertArrayElementAtIndex(list.arraySize);
                list.GetArrayElementAtIndex(list.arraySize - 1).objectReferenceValue = sh;
            }
            gs.ApplyModifiedPropertiesWithoutUndo();
            Debug.Log($"[PortBuildPipeline] always-included shaders: {list.arraySize}");
        }

        // One empty scene: the real scenes come from the game's data files.
        Directory.CreateDirectory("Assets/Scenes");
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        EditorSceneManager.SaveScene(scene, "Assets/Scenes/Host.unity");

        var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions
        {
            scenes = new[] { "Assets/Scenes/Host.unity" },
            locationPathName = apk,
            target = BuildTarget.Android,
            options = BuildOptions.None,
        });
        Debug.Log($"[PortBuildPipeline] BuildHost {report.summary.result} archs={archs} -> {apk}");
        if (report.summary.result != BuildResult.Succeeded) EditorApplication.Exit(1);
    }
}
