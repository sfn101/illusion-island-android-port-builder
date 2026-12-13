// Dev panel bridge: tools/devpanel.py pushes one command line to <persistentDataPath>/port_cmd.txt over adb; this runs it
// and answers on the Unity log with tag "[PortCmd]". The game's own debug functions are the ones its developers exposed
// to their (compiled-out) debug menu: every MonoBehaviour implementing IDebugControlOwner, e.g. CheatManager, WarpPoint.
// Commands: img [name] | atlases | pad <button> [n] | list | call <id> <method> [enumValue] | dump <id|TypeName> [field.path] | pos | tp <x> <y> | timescale <x> | fps | scene
//           texts | fx | tex <name part>   (read-only render facts: what each text / transition / texture gives the GPU)
// dump is read-only: it prints the live field values of an owner (by id) or of the first loaded object of a type, or
// a type's static fields, so a call's effect can be seen as before/after values.
using System;
using System.Collections;
using System.IO;
using System.Linq;
using System.Reflection;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace PortShim
{
    public class DevCommands : MonoBehaviour
    {
        const BindingFlags Inst = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public | BindingFlags.DeclaredOnly;
        static readonly string[] Lifecycle = { "Awake", "Start", "OnEnable", "OnDisable", "OnDestroy", "Update", "Initialise" };
        string _path;
        static DevCommands _self;
        static UnityEngine.InputSystem.Gamepad _pad;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Install()
        {
            var go = new GameObject("PortDevCommands") { hideFlags = HideFlags.HideAndDontSave };
            DontDestroyOnLoad(go);
            _self = go.AddComponent<DevCommands>();
            _self._path = Path.Combine(Application.persistentDataPath, "port_cmd.txt");
        }

        static void Say(string s) => Debug.Log("[PortCmd] " + s);

        IEnumerator Start()
        {
            while (true)
            {
                yield return new WaitForSecondsRealtime(0.5f);
                if (!File.Exists(_path)) continue;
                string line;
                try { line = File.ReadAllText(_path).Trim(); File.Delete(_path); }
                catch (Exception e) { Say("error reading command: " + e.Message); continue; }
                try { Run(line.Split(new[] { ' ' }, 4, StringSplitOptions.RemoveEmptyEntries)); }
                catch (Exception e) { Say($"error '{line}': {(e.InnerException ?? e).Message}"); }
            }
        }

        static MonoBehaviour[] Owners() => FindObjectsOfType<MonoBehaviour>(true)
            .Where(b => b && b.GetType().GetInterfaces().Any(i => i.Name == "IDebugControlOwner")).ToArray();

        static string Label(MonoBehaviour b)
        {
            string F(string n) => b.GetType().GetField(n, Inst)?.GetValue(b) as string;
            return F("_entryName") is string e && e.Length > 0 ? $"{F("_warpGroupName")}/{e}" : b.name;
        }

        const BindingFlags All = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;

        static Type FindType(string name) => AppDomain.CurrentDomain.GetAssemblies()
            .Select(asm => { try { return asm.GetTypes().FirstOrDefault(t => t.Name == name || t.FullName == name); } catch { return null; } })
            .FirstOrDefault(t => t != null);

        static FieldInfo FindField(Type t, string name)
        {
            for (; t != null; t = t.BaseType)
                if (t.GetField(name, All | BindingFlags.DeclaredOnly) is FieldInfo f) return f;
            return null;
        }

        static string Show(object v)
        {
            switch (v)
            {
                case null: return "null";
                case UnityEngine.Object u: return u ? $"{u.name} ({u.GetType().Name})" : "destroyed";
                case string str: return '"' + str + '"';
                case ICollection c: return $"{v.GetType().Name}[{c.Count}]";
                default: return v.GetType().IsPrimitive || v.GetType().IsEnum || v.GetType().Namespace == "UnityEngine" ? v.ToString() : v.GetType().Name + " {...}";
            }
        }

        static void Dump(string target, string path)
        {
            object obj = null; Type type;
            if (int.TryParse(target, out var id)) { obj = Owners().First(b => b.GetInstanceID() == id); type = obj.GetType(); }
            else
            {
                type = FindType(target) ?? throw new Exception("no type " + target);
                if (typeof(UnityEngine.Object).IsAssignableFrom(type)) obj = FindObjectOfType(type, true);
            }
            if (path != null)
                foreach (var part in path.Split('.'))
                {
                    var f = FindField(obj?.GetType() ?? type, part) ?? throw new Exception("no field " + part);
                    obj = f.GetValue(f.IsStatic ? null : obj);
                    type = obj?.GetType() ?? f.FieldType;
                }
            Say($"dump {target} {path} = {Show(obj)}");
            if (obj is IEnumerable seq && !(obj is string))
            {
                int i = 0;
                foreach (var e in seq) { if (i >= 40) { Say("  ..."); break; } Say($"  [{i++}] {Show(e)}"); }
                return;
            }
            int n = 0;
            for (var t = type; t != null && t != typeof(MonoBehaviour) && t != typeof(object); t = t.BaseType)
                foreach (var f in t.GetFields(All | BindingFlags.DeclaredOnly))
                {
                    if (!f.IsStatic && obj == null) continue;
                    if (n++ >= 80) { Say("  ..."); return; }
                    object v; try { v = f.GetValue(f.IsStatic ? null : obj); } catch (Exception e) { v = "<" + e.GetType().Name + ">"; }
                    Say($"  {(f.IsStatic ? "static " : "")}{f.Name} = {Show(v)}");
                }
        }

        static string Tex(Texture t) => t == null ? "null" : t is Texture2D t2
            ? $"{t2.name} {t2.format} {t2.width}x{t2.height} mips={t2.mipmapCount} gpuOk={SystemInfo.IsFormatSupported(t2.graphicsFormat, UnityEngine.Experimental.Rendering.FormatUsage.Sample)}"
            : $"{t.name} {t.GetType().Name} {t.width}x{t.height}";

        static string Mat(Material m) => m == null ? "null" : FormattableString.Invariant(
            $"mat={m.name} shader={m.shader.name} ok={m.shader.isSupported} q={m.renderQueue} kw=[{string.Join(",", m.shaderKeywords)}] tex={(m.HasProperty("_MainTex") ? Tex(m.GetTexture("_MainTex")) : "-")}");

        static string Prop(Material m, string p) => m != null && m.HasProperty(p) ? FormattableString.Invariant($" {p}={m.GetVector(p)}") : "";

        static string F(Material m, params string[] ps) =>
            m == null ? "" : string.Concat(ps.Where(m.HasProperty).Select(p => FormattableString.Invariant($" {p}={m.GetFloat(p):G4}")));

        static void Texts()
        {
            int n = 0;
            foreach (var b in FindObjectsOfType<MonoBehaviour>())
            {
                var t = b.GetType();
                var isTmp = false;
                for (var x = t; x != null; x = x.BaseType) if (x.Name == "TMP_Text") isTmp = true;
                if (!isTmp) continue;
                var txt = t.GetProperty("text")?.GetValue(b) as string ?? "";
                if (txt.Length == 0) continue;
                if (n++ >= 50) { Say("text ..."); break; }
                if (txt.Length > 24) txt = txt.Substring(0, 24);
                var g = b as UnityEngine.UI.Graphic;
                var m = g != null ? g.materialForRendering : b.GetComponent<Renderer>()?.sharedMaterial;
                var mesh = t.GetProperty("mesh")?.GetValue(b) as Mesh;
                var uv2 = new System.Collections.Generic.List<Vector4>();
                if (mesh != null) mesh.GetUVs(1, uv2);
                var vis = t.GetProperty("maxVisibleCharacters")?.GetValue(b);
                var info = t.GetProperty("textInfo")?.GetValue(b);
                var chars = info?.GetType().GetField("characterCount")?.GetValue(info);
                var alpha = g != null ? g.canvasRenderer.GetInheritedAlpha() : 1f;
                Say(FormattableString.Invariant($"text {t.Name} '{b.name}' \"{txt.Replace("\n", " ")}\" vis={vis} chars={chars} inh={alpha:F2} lossy={b.transform.lossyScale.x:G3} verts={(mesh ? mesh.vertexCount : -1)} v0={(mesh && mesh.vertexCount > 0 ? mesh.vertices[0].ToString("G4") : "-")} bounds={(mesh ? mesh.bounds.size.ToString("G4") : "-")} uv2[0]={(uv2.Count > 0 ? uv2[0].ToString("G4") : "-")} mat={(m ? m.name : "null")}{F(m, "_ScaleRatioA", "_GradientScale", "_Sharpness", "_FaceDilate", "_WeightNormal", "_ScaleX", "_ScaleY", "_PerspectiveFilter")}"));
            }
            Say($"texts end ({n})");
        }

        static void Fx()
        {
            foreach (var b in Resources.FindObjectsOfTypeAll<MonoBehaviour>().Where(b => b.gameObject.scene.IsValid() && b.GetType().Name.Contains("ScreenTransitionEffectVisual")))
            {
                Say($"fx {b.GetType().Name} '{b.name}' active={b.isActiveAndEnabled}");
                for (var t = b.GetType(); t != null && t != typeof(MonoBehaviour); t = t.BaseType)
                    foreach (var f in t.GetFields(All | BindingFlags.DeclaredOnly))
                    {
                        var v = f.GetValue(b);
                        if (v is Material m) Say($"  {f.Name}: {Mat(m)}{Prop(m, "_TextureScale")}{Prop(m, "_OpacityMask")}");
                        else if (v is Canvas c)
                        {
                            Say($"  {f.Name}: canvas enabled={c.enabled} mode={c.renderMode} cam={(c.worldCamera ? c.worldCamera.name : "none")} layer={c.sortingLayerName} order={c.sortingOrder} plane={c.planeDistance}");
                            foreach (var g in c.GetComponentsInChildren<UnityEngine.UI.Graphic>(true))
                                Say($"    graphic '{g.name}' {g.GetType().Name} active={g.isActiveAndEnabled} {Mat(g.materialForRendering)}");
                        }
                        else if (v is Transform tr) Say($"  {f.Name}: '{tr.name}' active={tr.gameObject.activeInHierarchy} pos={tr.position} renderer={(tr.GetComponent<Renderer>() is Renderer rr ? Mat(rr.sharedMaterial) : "none")}");
                    }
            }
            Say("fx end");
        }

        static IEnumerator Press(string name, int count)
        {
            if (_pad == null) _pad = UnityEngine.InputSystem.InputSystem.AddDevice<UnityEngine.InputSystem.Gamepad>("PortDevPad");
            var map = new System.Collections.Generic.Dictionary<string, UnityEngine.InputSystem.LowLevel.GamepadButton>
            {
                ["south"] = UnityEngine.InputSystem.LowLevel.GamepadButton.South, ["east"] = UnityEngine.InputSystem.LowLevel.GamepadButton.East,
                ["up"] = UnityEngine.InputSystem.LowLevel.GamepadButton.DpadUp, ["down"] = UnityEngine.InputSystem.LowLevel.GamepadButton.DpadDown,
                ["left"] = UnityEngine.InputSystem.LowLevel.GamepadButton.DpadLeft, ["right"] = UnityEngine.InputSystem.LowLevel.GamepadButton.DpadRight,
                ["start"] = UnityEngine.InputSystem.LowLevel.GamepadButton.Start,
            };
            if (!map.TryGetValue(name, out var b)) { Say("pad: unknown button " + name); yield break; }
            for (int i = 0; i < count; i++)
            {
                UnityEngine.InputSystem.InputSystem.QueueStateEvent(_pad, new UnityEngine.InputSystem.LowLevel.GamepadState().WithButton(b));
                yield return new WaitForSecondsRealtime(0.12f);
                UnityEngine.InputSystem.InputSystem.QueueStateEvent(_pad, new UnityEngine.InputSystem.LowLevel.GamepadState());
                yield return new WaitForSecondsRealtime(0.35f);
            }
            Say($"ok pad {name} x{count}");
        }

        static void Run(string[] a)
        {
            switch (a.Length > 0 ? a[0] : "")
            {
                case "list":
                    Say("begin");
                    foreach (var b in Owners())
                        foreach (var m in b.GetType().GetMethods(Inst).Where(m => m.ReturnType == typeof(void) && !Lifecycle.Contains(m.Name) && !m.Name.Contains(".")))
                        {
                            var p = m.GetParameters();
                            if (p.Length == 0) Say($"item {b.GetInstanceID()}|{b.GetType().Name}|{Label(b)}|{m.Name}|");
                            else if (p.Length == 1 && p[0].ParameterType.IsEnum)
                                foreach (var v in Enum.GetNames(p[0].ParameterType)) Say($"item {b.GetInstanceID()}|{b.GetType().Name}|{Label(b)}|{m.Name}|{v}");
                        }
                    Say("end");
                    break;
                case "call":
                    var owner = Owners().First(b => b.GetInstanceID() == int.Parse(a[1]));
                    var method = owner.GetType().GetMethod(a[2], Inst);
                    var args = a.Length > 3 ? new[] { Enum.Parse(method.GetParameters()[0].ParameterType, a[3]) } : null;
                    method.Invoke(owner, args);
                    Say($"ok {owner.GetType().Name}.{a[2]} {(a.Length > 3 ? a[3] : "")} on {Label(owner)}");
                    break;
                case "dump":
                    Dump(a[1], a.Length > 2 ? a[2] : null);
                    break;
                case "timescale":
                    Time.timeScale = float.Parse(a[1], System.Globalization.CultureInfo.InvariantCulture);
                    Say($"ok timescale={Time.timeScale}");
                    break;
                case "fps":
                    Say($"fps={1f / Time.smoothDeltaTime:F1} frame={Time.frameCount} mem={UnityEngine.Profiling.Profiler.GetTotalAllocatedMemoryLong() / 1048576}MB");
                    break;
                case "pos":
                    var player = FindObjectsOfType<MonoBehaviour>().FirstOrDefault(b => b.GetType().Name == "PlayerCharacter");
                    if (!player) { Say("pos error: no player in a level"); break; }
                    var at = player.transform.position;
                    Say(FormattableString.Invariant($"pos {at.x:F2} {at.y:F2} {player.gameObject.scene.name}"));
                    break;
                case "tp":
                    // The game's own fast-travel move (fade, move, stream the area); unlike WarpPoint it changes no progression.
                    var svc = FindObjectsOfType<MonoBehaviour>().First(b => b.GetType().Name == "PlayerTeleportService");
                    var api = svc.GetType().GetInterfaces().First(i => i.Name == "IPlayerTeleportService");
                    var dataType = api.GetMethod("TeleportTo").GetParameters()[0].ParameterType.Assembly.GetType("Dlala.Tomes.World.PlayerTeleport.PlayerTeleporterData");
                    var data = Activator.CreateInstance(dataType);
                    var inv = System.Globalization.CultureInfo.InvariantCulture;
                    dataType.GetField("_teleportPosition", Inst).SetValue(data, new Vector2(float.Parse(a[1], inv), float.Parse(a[2], inv)));
                    api.GetMethod("TeleportTo").Invoke(svc, new[] { data });
                    Say($"ok tp {a[1]} {a[2]}");
                    break;
                case "texts":
                    Texts();
                    break;
                case "fx":
                    Fx();
                    break;
                case "tex":
                    foreach (var t in Resources.FindObjectsOfTypeAll<Texture2D>().Where(t => t.name.IndexOf(a[1], StringComparison.OrdinalIgnoreCase) >= 0).Take(30))
                        Say("tex " + Tex(t));
                    Say("tex end");
                    break;
                case "zt":
                    // TMP's 3D TextMeshPro writes unity_GUIZTestMode=4 into the shared font material; UI text then depth-tests.
                    foreach (var m in Resources.FindObjectsOfTypeAll<Material>().Where(m => m.shader && m.shader.name.StartsWith("TextMeshPro")))
                    {
                        if (a.Length > 1) m.SetFloat("unity_GUIZTestMode", float.Parse(a[1], System.Globalization.CultureInfo.InvariantCulture));
                        Say($"zt {m.GetFloat("unity_GUIZTestMode")} {m.name}");
                    }
                    Say("zt end");
                    break;
                case "kw":
                    Say("global keywords: " + string.Join(" ", Shader.enabledGlobalKeywords.Select(k => k.name)));
                    break;
                case "tmp":
                    var texts = FindObjectsOfType<MonoBehaviour>().Where(b => { for (var x = b.GetType(); x != null; x = x.BaseType) if (x.Name == "TMP_Text") return true; return false; }).ToArray();
                    if (a[1] == "shader")
                    {
                        var sh = Shader.Find(string.Join(" ", a.Skip(2)));
                        if (!sh) { Say("tmp error: shader not found"); break; }
                        int n = 0;
                        foreach (var m in Resources.FindObjectsOfTypeAll<Material>().Where(m => m.shader && m.shader.name == "TextMeshPro/Distance Field")) { m.shader = sh; n++; }
                        Say($"ok tmp shader -> {sh.name} on {n} materials");
                    }
                    else
                    {
                        foreach (var b in texts) b.GetType().GetMethod("ForceMeshUpdate", new[] { typeof(bool), typeof(bool) })?.Invoke(b, new object[] { true, true });
                        Say($"ok tmp refresh on {texts.Length} texts");
                    }
                    break;
                case "pad": // pad <south|east|up|down|left|right|start> [count]: press a virtual gamepad button
                    var button = a.Length > 1 ? a[1] : "south";
                    var count = a.Length > 2 && int.TryParse(a[2], out var c) ? c : 1;
                    _self.StartCoroutine(Press(button, count));
                    break;
                case "img": // img [name part]: sprite and texture each visible Image is bound to (late-binding atlas checks)
                    var part = a.Length > 1 ? string.Join(" ", a.Skip(1)) : "";
                    foreach (var im in FindObjectsOfType<UnityEngine.UI.Image>().Where(i => i.sprite && i.canvas && i.canvas.enabled &&
                             (part == "" || i.name.IndexOf(part, StringComparison.OrdinalIgnoreCase) >= 0 || i.sprite.name.IndexOf(part, StringComparison.OrdinalIgnoreCase) >= 0)).Take(40))
                    {
                        var st = im.sprite.texture;
                        Say($"img '{im.name}' sprite='{im.sprite.name}' packed={im.sprite.packed} tex={(st ? $"'{st.name}' id={st.GetInstanceID()} {st.width}x{st.height}" : "NULL")} mainTex={(im.mainTexture ? im.mainTexture.GetInstanceID().ToString() : "null")}");
                    }
                    Say("img end");
                    break;
                case "sprite": // sprite <name part>: every live Sprite object with that name and its texture (finds art that outlived its scene)
                    var sn = string.Join(" ", a.Skip(1));
                    foreach (var s in Resources.FindObjectsOfTypeAll<Sprite>().Where(s => s.name.IndexOf(sn, StringComparison.OrdinalIgnoreCase) >= 0).Take(30))
                        Say($"sprite '{s.name}' id={s.GetInstanceID()} tex={(s.texture ? $"'{s.texture.name}' id={s.texture.GetInstanceID()}" : "NULL")}");
                    Say("sprite end");
                    break;
                case "atlases": // loaded SpriteAtlas objects and the texture their sprites use
                    foreach (var sa in Resources.FindObjectsOfTypeAll<UnityEngine.U2D.SpriteAtlas>())
                    {
                        var sp = new Sprite[1];
                        var n = sa.spriteCount > 0 ? sa.GetSprites(sp) : 0;
                        var tx = n > 0 && sp[0] ? sp[0].texture : null;
                        Say($"atlas '{sa.name}' tag='{sa.tag}' sprites={sa.spriteCount} tex={(tx ? $"'{tx.name}' id={tx.GetInstanceID()}" : "none")}");
                        if (n > 0 && sp[0]) Destroy(sp[0]); // GetSprites returns clones
                    }
                    Say("atlases end");
                    break;
                case "scene":
                    Say("scenes: " + string.Join(", ", Enumerable.Range(0, SceneManager.sceneCount).Select(i => SceneManager.GetSceneAt(i).name)));
                    break;
                default:
                    Say("unknown command; use list | call <id> <method> [enum] | dump | pos | tp <x> <y> | timescale <x> | fps | scene | texts | fx | tex <name>");
                    break;
            }
        }
    }
}
