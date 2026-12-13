// Batchmode stage: compile decompiled shaders for Android (GLES3 only, Mali-G52 target) into one AssetBundle.
// Input: Assets/Shaders/** (decompiled) and Assets/variants.txt ("<shader name>\t<space-separated keywords>" per line).
// Shader_feature variants are only compiled when a material uses them, so one material is made per original keyword set.
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Rendering;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;

public static class ShaderCompileStage
{
    public static void Run()
    {
        var outDir = System.Environment.GetEnvironmentVariable("SHADER_BUNDLE_OUT") ?? "Build/Shaders";
        PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.Android, false);
        PlayerSettings.SetGraphicsAPIs(BuildTarget.Android, new[] { GraphicsDeviceType.OpenGLES3 }); // Mali-G52 (RG505): GLES 3.2 only by project rule, no Vulkan
        AssetDatabase.Refresh();
        // URP strips every variant of its 2D passes unless a URP asset with a 2D renderer is active (the game's setup).
        var r2d = ScriptableObject.CreateInstance<Renderer2DData>();
        AssetDatabase.CreateAsset(r2d, "Assets/Port2DRenderer.asset");
        var urp = UniversalRenderPipelineAsset.Create(r2d);
        AssetDatabase.CreateAsset(urp, "Assets/PortURP.asset");
        GraphicsSettings.renderPipelineAsset = urp;
        QualitySettings.renderPipeline = urp;

        Directory.CreateDirectory("Assets/Materials");
        var assets = new List<string>();
        var missing = new HashSet<string>();
        int i = 0;
        foreach (var line in File.ReadAllLines("Assets/variants.txt"))
        {
            var parts = line.Split('\t');
            var shader = Shader.Find(parts[0]);
            if (shader == null) { missing.Add(parts[0]); continue; }
            var path = AssetDatabase.GetAssetPath(shader);
            if (!assets.Contains(path)) assets.Add(path);
            var mat = new Material(shader) { shaderKeywords = parts.Length > 1 ? parts[1].Split(' ').Where(k => k.Length > 0).ToArray() : new string[0] };
            var matPath = $"Assets/Materials/m{i++}.mat";
            AssetDatabase.CreateAsset(mat, matPath);
            assets.Add(matPath);
        }
        foreach (var m in missing) Debug.LogError($"[ShaderCompileStage] MISSING shader '{m}'");
        foreach (var s in AssetDatabase.FindAssets("t:Shader", new[] { "Assets/Shaders" }).Select(AssetDatabase.GUIDToAssetPath))
        {
            var sh = AssetDatabase.LoadAssetAtPath<Shader>(s);
            if (ShaderUtil.ShaderHasError(sh))
                foreach (var msg in ShaderUtil.GetShaderMessages(sh).Where(x => x.severity == ShaderCompilerMessageSeverity.Error))
                    Debug.LogError($"[ShaderCompileStage] PARSE '{sh.name}': {msg.message} (line {msg.line})");
        }
        AssetDatabase.SaveAssets();

        Directory.CreateDirectory(outDir);
        var build = new AssetBundleBuild { assetBundleName = "android_shaders", assetNames = assets.ToArray() };
        var manifest = BuildPipeline.BuildAssetBundles(outDir, new[] { build },
            BuildAssetBundleOptions.ForceRebuildAssetBundle | BuildAssetBundleOptions.ChunkBasedCompression, BuildTarget.Android);
        Debug.Log($"[ShaderCompileStage] DONE materials={i} shaders={assets.Count - i} ok={manifest != null}");
        if (manifest == null) EditorApplication.Exit(1);
    }
}
