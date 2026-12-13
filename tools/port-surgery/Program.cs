// port-surgery: retarget a Unity 2021.3 Windows player's data to Android (GLES3) without rebuilding it.
//
//   PortSurgery file <in> <out> <shaders.bundle> <classdata.tpk>   one serialized file (.assets, levelN, globalgamemanagers) or one bundle
//   PortSurgery tree <inDir> <outDir> <shaders.bundle> <classdata.tpk>   every *.bundle below inDir, same relative layout
//
// For every serialized file: m_TargetPlatform -> Android (13); each Shader object is replaced by the GLES3 build of the
// same name from <shaders.bundle> (path id kept, so materials still resolve); BuildSettings.m_GraphicsAPIs -> [GLES3].
// Writes a one-line summary per file; exits 1 if any file failed.
//
//   PortSurgery redirect <in.dll> <out.dll>   rewrite calls to desktop-only Unity APIs onto PortShim (unity_overlay/PortShim)
using System.Collections.Concurrent;
using AssetsTools.NET;
using AssetsTools.NET.Extra;


if (args.Length == 3 && args[0] == "redirect")
    return Redirect.Run(args[1], args[2]);
if (args.Length != 5 || (args[0] != "file" && args[0] != "tree"))
{
    Console.Error.WriteLine("usage: PortSurgery file|tree <in> <out> <shaders.bundle> <classdata.tpk> | redirect <in.dll> <out.dll>");
    return 2;
}
var src = new ShaderSource(args[3]);
var tpk = args[4];
if (args[0] == "file")
    return Retarget.One(args[1], args[2], src, tpk) ? 0 : 1;

var files = Directory.EnumerateFiles(args[1], "*.bundle", SearchOption.AllDirectories).ToList();
var failed = new ConcurrentBag<string>();
Parallel.ForEach(files, new ParallelOptions { MaxDegreeOfParallelism = Environment.ProcessorCount }, f =>
{
    var o = Path.Combine(args[2], Path.GetRelativePath(args[1], f));
    Directory.CreateDirectory(Path.GetDirectoryName(o)!);
    if (!Retarget.One(f, o, src, tpk)) failed.Add(f);
});
Console.WriteLine($"tree: {files.Count - failed.Count}/{files.Count} ok");
return failed.IsEmpty ? 0 : 1;

/// GLES3-compiled shaders, read once and handed out as fresh copies (AssetsManager is not thread-safe).
class ShaderSource
{
    readonly AssetsManager am = new();
    readonly AssetsFileInstance inst;
    readonly Dictionary<string, AssetFileInfo> byName = new();
    readonly Dictionary<long, string> nameById = new();

    public ShaderSource(string bundlePath)
    {
        var bun = am.LoadBundleFile(bundlePath);
        inst = am.LoadAssetsFileFromBundle(bun, 0);
        foreach (var info in inst.file.GetAssetsOfType(AssetClassID.Shader))
        {
            var name = am.GetBaseField(inst, info)["m_ParsedForm"]["m_Name"].AsString;
            byName[name] = info;
            nameById[info.PathId] = name;
        }
    }

    public int Count => byName.Count;

    /// Copy of the compiled shader with dependencies (fallback shaders) re-pointed at same-named shaders in the target.
    public AssetTypeValueField? Get(string name, Func<string, long?> targetPathIdOf)
    {
        lock (am)
        {
            if (!byName.TryGetValue(name, out var info)) return null;
            var bf = am.GetBaseField(inst, info);
            var deps = bf["m_Dependencies"]["Array"];
            deps.Children = deps.Children.Where(p =>
            {
                var depName = p["m_FileID"].AsInt == 0 && nameById.TryGetValue(p["m_PathID"].AsLong, out var n) ? n : null;
                var target = depName == null ? null : targetPathIdOf(depName);
                if (target == null) return false;
                p["m_FileID"].AsInt = 0;
                p["m_PathID"].AsLong = target.Value;
                return true;
            }).ToList();
            bf["m_NonModifiableTextures"]["Array"].Children.Clear();
            return bf;
        }
    }
}

static class Retarget
{
    const uint Android = 13;
    const int GLES3 = 11;

    public static bool One(string inPath, string outPath, ShaderSource src, string tpk)
    {
        var am = new AssetsManager();
        try
        {
            var isBundle = File.ReadAllBytes(inPath).AsSpan(0, 7).SequenceEqual("UnityFS"u8);
            string summary;
            if (isBundle)
            {
                var bun = am.LoadBundleFile(inPath);
                var dirs = bun.file.BlockAndDirInfo.DirectoryInfos;
                var stats = new List<string>();
                for (int i = 0; i < dirs.Count; i++)
                {
                    if (!bun.file.IsAssetsFile(i)) continue;
                    var inst = am.LoadAssetsFileFromBundle(bun, i);
                    stats.Add(Patch(am, inst, src));
                    dirs[i].SetNewData(inst.file);
                }
                var tmp = outPath + ".tmp";
                using (var w = new AssetsFileWriter(tmp)) bun.file.Write(w);
                var unpacked = new AssetBundleFile();
                using (var r = new AssetsFileReader(tmp))
                {
                    unpacked.Read(r);
                    using var w = new AssetsFileWriter(outPath);
                    unpacked.Pack(w, AssetBundleCompressionType.LZ4);
                }
                unpacked.Close();
                File.Delete(tmp);
                summary = string.Join(" ", stats);
            }
            else
            {
                var inst = am.LoadAssetsFile(inPath, false);
                if (!inst.file.Metadata.TypeTreeEnabled)
                {
                    am.LoadClassPackage(tpk);
                    am.LoadClassDatabaseFromPackage(inst.file.Metadata.UnityVersion);
                }
                summary = Patch(am, inst, src);
                using var w = new AssetsFileWriter(outPath);
                inst.file.Write(w);
            }
            Console.WriteLine($"ok   {Path.GetFileName(inPath)} {summary}");
            return true;
        }
        catch (Exception e)
        {
            Console.WriteLine($"FAIL {Path.GetFileName(inPath)}: {e.GetType().Name}: {e.Message}");
            return false;
        }
        finally
        {
            am.UnloadAll(true);
        }
    }

    static string Patch(AssetsManager am, AssetsFileInstance inst, ShaderSource src)
    {
        inst.file.Metadata.TargetPlatform = Android;
        var shaders = inst.file.GetAssetsOfType(AssetClassID.Shader)
            .Select(i => (info: i, name: am.GetBaseField(inst, i)["m_ParsedForm"]["m_Name"].AsString)).ToList();
        var idByName = shaders.GroupBy(s => s.name).ToDictionary(g => g.Key, g => g.First().info.PathId);
        int swapped = 0;
        var missing = new List<string>();
        foreach (var (info, name) in shaders)
        {
            var bf = src.Get(name, n => idByName.TryGetValue(n, out var id) ? id : null);
            if (bf == null) { missing.Add(name); continue; }
            info.SetNewData(bf);
            swapped++;
        }
        foreach (var info in inst.file.GetAssetsOfType(AssetClassID.BuildSettings))
        {
            var bf = am.GetBaseField(inst, info);
            var apis = bf["m_GraphicsAPIs"]["Array"];
            var item = ValueBuilder.DefaultValueFieldFromArrayTemplate(apis);
            item.AsInt = GLES3;
            apis.Children = new List<AssetTypeValueField> { item };
            info.SetNewData(bf);
        }
        // Built-in shaders the Android player needs but a Windows build never always-includes (video decode).
        // PORT_BUILTIN_EXTRA_IDS: "id=name,..." in the host APK's unity_builtin_extra (fixed ids in every 2021.3 player).
        var extra = (Environment.GetEnvironmentVariable("PORT_BUILTIN_EXTRA_IDS") ?? "")
            .Split(',', StringSplitOptions.RemoveEmptyEntries).Select(e => e.Split('=', 2))
            .ToDictionary(e => e[1], e => long.Parse(e[0]));
        var extraIds = extra.Values.ToList();
        var extraFile = inst.file.Metadata.Externals.FindIndex(e => e.PathName.EndsWith("unity_builtin_extra")) + 1;
        foreach (var info in inst.file.GetAssetsOfType(AssetClassID.GraphicsSettings))
        {
            if (extraIds.Count == 0 || extraFile == 0) break;
            var bf = am.GetBaseField(inst, info);
            var inc = bf["m_AlwaysIncludedShaders"]["Array"];
            var have = inc.Children.Where(c => c["m_FileID"].AsInt == extraFile).Select(c => c["m_PathID"].AsLong).ToHashSet();
            foreach (var id in extraIds.Where(id => !have.Contains(id)))
            {
                var item = ValueBuilder.DefaultValueFieldFromArrayTemplate(inc);
                item["m_FileID"].AsInt = extraFile;
                item["m_PathID"].AsLong = id;
                inc.Children.Add(item);
            }
            info.SetNewData(bf);
        }
        // Shader.Find goes through ScriptMapper's name table; the Windows build left these names pointing at nothing.
        foreach (var info in inst.file.GetAssetsOfType(AssetClassID.ScriptMapper))
        {
            if (extraFile == 0) break;
            var bf = am.GetBaseField(inst, info);
            foreach (var pair in bf["m_Shaders"]["m_ObjectToName"]["Array"].Children)
                if (extra.TryGetValue(pair["second"].AsString, out var id))
                {
                    pair["first"]["m_FileID"].AsInt = extraFile;
                    pair["first"]["m_PathID"].AsLong = id;
                }
            info.SetNewData(bf);
        }
        return $"[{inst.name}: shaders {swapped}/{shaders.Count}{(missing.Count > 0 ? " MISSING " + string.Join("|", missing) : "")}]";
    }
}

/// Desktop-only engine calls -> same-signature static methods in our PortShim assembly (compiled by the host project).
static class Redirect
{
    static readonly Dictionary<string, (string type, string method)> Map = new()
    {
        ["UnityEngine.Screen::get_mainWindowDisplayInfo"] = ("PortShim.ScreenShim", "MainWindowDisplayInfo"),
        ["UnityEngine.Screen::get_resolutions"] = ("PortShim.ScreenShim", "Resolutions"),
        ["ProjectSettings::set_AtlasQuality"] = ("PortShim.QualityShim", "SetAtlasQuality"),
        ["Dlala.Tomes.PauseUI.UIOptionsList::Activate"] = ("PortShim.OptionsShim", "Activate"),
        ["AkSoundEngine::SetCurrentLanguage"] = ("PortShim.VoiceShim", "SetCurrentLanguage"),
        ["Dlala.Tomes.PauseUI.UIOptionsList::OnFontLocaleChanged"] = ("PortShim.OptionsShim", "OnFontLocaleChanged"),
        // Save Files entry/page texts (SavesShim); only the no-argument overload is called in these dlls.
        ["Dlala.Tomes.PauseUI.dll|UnityEngine.Localization.LocalizedString::GetLocalizedString"] = ("PortShim.SavesShim", "GetLocalizedString"),
        ["Dlala.Tomes.UI.dll|UnityEngine.Localization.LocalizedString::GetLocalizedString"] = ("PortShim.SavesShim", "GetLocalizedString"),
        // title Settings opening a page: Save Files entry is added then, never while the menu loads (SavesShim)
        ["Dlala.Tomes.InitialPlayerEngagement.dll|Dlala.Tomes.PauseUI.PauseMenuPageUI::Activate"] = ("PortShim.SavesShim", "ActivatePage"),
        // only the language page calls these two: its voice row shows the shipped voices only
        ["Dlala.Tomes.PauseUI.dll|Dlala.Tomes.Application.GameSettings.IGeneralSettingsProvider::SetVOLocale"] = ("PortShim.VoiceShim", "SetVOLocale"),
        ["Dlala.Tomes.PauseUI.dll|Dlala.Tomes.Application.GameSettings.IGeneralSettingsProvider::get_VOLocaleIndex"] = ("PortShim.VoiceShim", "VOLocaleIndex"),
    };

    public static int Run(string input, string output)
    {
        using var module = Mono.Cecil.ModuleDefinition.ReadModule(input, new Mono.Cecil.ReaderParameters { InMemory = true });
        var shim = new Mono.Cecil.AssemblyNameReference("PortShim", new Version(0, 0, 0, 0));
        var n = 0;
        foreach (var body in module.GetTypes().SelectMany(t => t.Methods).Where(m => m.HasBody).Select(m => m.Body))
            foreach (var ins in body.Instructions)
            {
                if (ins.Operand is not Mono.Cecil.MethodReference mr) continue;
                var key = $"{mr.DeclaringType.FullName}::{mr.Name}";
                if (!Map.TryGetValue($"{Path.GetFileName(input)}|{key}", out var to) && !Map.TryGetValue(key, out to)) continue;
                if (!module.AssemblyReferences.Contains(shim)) module.AssemblyReferences.Add(shim);
                var dot = to.type.LastIndexOf('.');
                var type = new Mono.Cecil.TypeReference(to.type[..dot], to.type[(dot + 1)..], module, shim);
                var target = new Mono.Cecil.MethodReference(to.method, mr.ReturnType, type) { HasThis = false };
                if (mr.HasThis) target.Parameters.Add(new Mono.Cecil.ParameterDefinition(mr.DeclaringType)); // instance -> static(self, ...)
                foreach (var p in mr.Parameters) target.Parameters.Add(new Mono.Cecil.ParameterDefinition(p.ParameterType));
                ins.OpCode = Mono.Cecil.Cil.OpCodes.Call;
                ins.Operand = target;
                n++;
            }
        module.Write(output);
        Console.WriteLine($"redirect: {n} call(s) in {Path.GetFileName(input)}");
        return n > 0 ? 0 : 1;
    }
}
