// Read-only device facts for the open visual bugs (tag "[PortDiag]"): title logo, player trail, skinned sprites, resolution.
// Kept for future bugs; the builder leaves it out with --no-diagnostics (or profile "diagnostics": false).
using System.Collections;
using System.Linq;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace PortShim
{
    public class RenderDiagnostics : MonoBehaviour
    {
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Install()
        {
            var go = new GameObject("PortDiag") { hideFlags = HideFlags.HideAndDontSave };
            DontDestroyOnLoad(go);
            var d = go.AddComponent<RenderDiagnostics>();
            d.LogFile();
            SceneManager.sceneLoaded += (s, m) => d.StartCoroutine(d.Dump(s.name));
            d.StartCoroutine(d.Movers());
            // Atlas health check: costs nothing during play, runs once after each burst of atlas requests/loads.
            UnityEngine.U2D.SpriteAtlasManager.atlasRequested += (tag, cb) => d.OnAtlasEvent(tag, null);
            UnityEngine.U2D.SpriteAtlasManager.atlasRegistered += at => d.OnAtlasEvent(at.tag, at);
        }

        void LogFile()
        {
            // Our own lines also go to files/port_diag.log (the system log is small and scrolls away). Only "[Port..."
            // lines, written as they happen; the previous run is kept as port_diag.old.log. Read: adb pull.
            var path = System.IO.Path.Combine(Application.persistentDataPath, "port_diag.log");
            try { if (System.IO.File.Exists(path)) System.IO.File.Copy(path, System.IO.Path.ChangeExtension(path, ".old.log"), true); System.IO.File.Delete(path); }
            catch (System.Exception e) { Debug.LogWarning("[PortDiag] log file: " + e.Message); }
            Application.logMessageReceived += (msg, stack, type) =>
            {
                if (!msg.StartsWith("[Port")) return;
                try { System.IO.File.AppendAllText(path, $"{System.DateTime.Now:HH:mm:ss.fff} {type} {msg}\n"); } catch { } // never break the game over a log line
            };
        }

        // Late-binding atlas health, three failure kinds (any screen; sprites only, never shaders or materials):
        // STALE SPRITE    alive, no texture, while its atlas IS loaded: it outlived a freed copy of that atlas and Unity
        //                 binds sprites only when they load, so it stays white/garbled (2026-12-11: our menu page copy
        //                 sat in an always-loaded scene and kept menu sprites alive across a level).
        // LOST TEXTURE    had a texture at the previous check, still alive, now none: its atlas was freed under it,
        //                 even if that atlas never comes back (the player-count page in the same bug).
        // NOT LOADED      atlas tags Unity asked for that the game never loaded: missing art (info; a few are normal).
        // Holds no Unity objects between checks (ids and tags only): a kept SpriteAtlas reference survives
        // Resources.UnloadUnusedAssets and can itself cause the stale art it reports (suspected 2026-12-11).
        readonly System.Collections.Generic.HashSet<string> _requested = new System.Collections.Generic.HashSet<string>();
        readonly System.Collections.Generic.HashSet<string> _registered = new System.Collections.Generic.HashSet<string>(); // tags the game handed to Unity
        System.Collections.Generic.HashSet<int> _bound = new System.Collections.Generic.HashSet<int>();
        readonly System.Collections.Generic.HashSet<int> _warned = new System.Collections.Generic.HashSet<int>();
        float _lastAtlas;
        bool _checkQueued;

        void OnAtlasEvent(string tag, UnityEngine.U2D.SpriteAtlas atlas)
        {
            if (atlas) _registered.Add(tag); else _requested.Add(tag);
            _lastAtlas = Time.realtimeSinceStartup;
            if (!_checkQueued) { _checkQueued = true; StartCoroutine(AtlasCheck()); }
        }

        void Warn(Sprite s, string what)
        {
            if (_warned.Add(s.GetInstanceID()) && _warned.Count <= 50) // once per sprite, capped per session
                Debug.LogWarning($"[PortWarn] {what} '{s.name}' (id {s.GetInstanceID()})");
        }

        IEnumerator AtlasCheck()
        {
            var wait = new WaitForSecondsRealtime(1f);
            while (Time.realtimeSinceStartup - _lastAtlas < 2f) yield return wait; // let the loading burst finish
            _checkQueued = false;
            var clock = System.Diagnostics.Stopwatch.StartNew();
            // Looked up now, dropped after the check; only atlases the game registered (others in memory are still loading).
            var live = Resources.FindObjectsOfTypeAll<UnityEngine.U2D.SpriteAtlas>().Where(a => _registered.Contains(a.tag)).ToArray();
            int stale = 0, lost = 0;
            var bound = new System.Collections.Generic.HashSet<int>();
            var sprites = Resources.FindObjectsOfTypeAll<Sprite>();
            foreach (var s in sprites)
            {
                var id = s.GetInstanceID();
                if (s.texture) { bound.Add(id); continue; }
                var atlas = live.FirstOrDefault(a => a.CanBindTo(s));
                if (atlas) { stale++; Warn(s, $"STALE SPRITE: no texture while its atlas '{atlas.tag}' is loaded; outlived a freed copy of it (kept alive by UI in the wrong scene or a static reference), draws white/garbled:"); }
                else if (_bound.Contains(id)) { lost++; Warn(s, "LOST TEXTURE: had one at the last check, still alive, atlas freed under it; draws white/garbled if shown:"); }
                // else: never bound and its atlas is not loaded = waiting for its atlas, normal
            }
            _bound = bound;
            var liveTags = new System.Collections.Generic.HashSet<string>(live.Select(a => a.tag));
            var missing = _requested.Where(tag => !liveTags.Contains(tag)).ToList();
            _requested.Clear();
            Debug.Log($"[PortDiag] atlas check: {sprites.Length} sprites, {live.Length} atlases, {stale} stale, {lost} lost, " +
                      $"{missing.Count} requested-not-loaded{(missing.Count > 0 ? " (" + string.Join(", ", missing.Take(8)) + (missing.Count > 8 ? ", ..." : "") + ")" : "")}, " +
                      $"{clock.ElapsedMilliseconds} ms");
            if (stale + lost > 0) Debug.LogWarning($"[PortWarn] atlas check: {stale} stale + {lost} lost sprite(s) in scene '{SceneManager.GetActiveScene().name}'");
        }

        // Every 20 s: visible renderers whose bounds move/resize within 0.5 s (CPU-side animation) and, separately, those
        // with shader sway set (GPU-side, bounds static). Finds what drives the over-swinging keys / hanging bundle.
        IEnumerator Movers()
        {
            var mpb = new MaterialPropertyBlock();
            while (true)
            {
                yield return new WaitForSeconds(20f);
                var cam = Camera.allCameras.FirstOrDefault(c => c.name == "Game Camera");
                if (!cam) continue;
                var planes = GeometryUtility.CalculateFrustumPlanes(cam);
                var vis = FindObjectsOfType<Renderer>().Where(r => r.enabled && r.isVisible && GeometryUtility.TestPlanesAABB(planes, r.bounds)).ToList();
                var before = vis.ToDictionary(r => r, r => r.bounds);
                yield return new WaitForSeconds(0.5f);
                int n = 0;
                foreach (var r in vis.Where(r => r))
                {
                    var a = before[r]; var b = r.bounds;
                    bool moved = (a.center - b.center).magnitude > 0.3f || Mathf.Abs(a.size.y - b.size.y) > 0.15f * Mathf.Max(a.size.y, 0.01f);
                    r.GetPropertyBlock(mpb);
                    var sway = mpb.GetVector("_AnimationSwayParams");
                    bool swaying = sway != Vector4.zero;
                    if ((!moved && !swaying) || n++ >= 12 || r is ParticleSystemRenderer) continue;
                    var comps = string.Join(",", r.GetComponentsInParent<Component>().Select(c => c.GetType().Name).Where(t => t != "Transform").Distinct().Take(10));
                    Debug.Log($"[PortDiag] mover '{r.name}' {r.GetType().Name} moved={moved} dy={b.center.y - a.center.y:F2} h={a.size.y:F2}->{b.size.y:F2} " +
                              $"shader={(r.sharedMaterial ? r.sharedMaterial.shader.name : "null")} sway={sway} mask={mpb.GetVector("_AnimationMaskParams")} " +
                              $"cbounds={mpb.GetVector("_CompositeBounds")} wind={mpb.GetFloat("_WindMultiplier")} skew={mpb.GetVector("_Skew")} comps=[{comps}]");
                }
            }
        }

        // mainTexture logs an error for shaders without _MainTex (e.g. procedural Particle SDF): ask first.
        static string Tex(Material m) => m && m.HasProperty("_MainTex") && m.mainTexture ? m.mainTexture.name : "null";

        static string Prop(object o, string name) => o?.GetType().GetProperty(name)?.GetValue(o)?.ToString() ?? "null";

        IEnumerator Dump(string scene)
        {
            yield return new WaitForSeconds(6f);
            Debug.Log($"[PortDiag] scene '{scene}' screen={Screen.width}x{Screen.height} display={Screen.currentResolution} " +
                      $"threading={SystemInfo.renderingThreadingMode}");

            // Title logo vs a vine that does show (same atlas and shader): what differs in placement/sorting.
            // Repeated for a minute so one sample lands on the real title screen, not the warning before it.
            int passes = scene.Contains("Frontend") || scene.Contains("Menu") ? 12 : 1;
            for (int pass = 0; pass < passes; pass++)
            {
            foreach (var cr in FindObjectsOfType<CanvasRenderer>().Where(c => c.name.StartsWith("Logo") || c.name.Contains("Vine Top Middle")))
            {
                var img = cr.GetComponents<Component>().FirstOrDefault(c => c.GetType().Name == "Image");
                var sprite = img?.GetType().GetProperty("sprite")?.GetValue(img) as Sprite;
                var mat = img?.GetType().GetProperty("materialForRendering")?.GetValue(img) as Material;
                var corners = new Vector3[4];
                ((RectTransform)cr.transform).GetWorldCorners(corners);
                var canvas = cr.GetComponentInParent<Canvas>();
                int layerBit = 1 << cr.gameObject.layer;
                var seenBy = string.Join(",", Camera.allCameras.Where(c => (c.cullingMask & layerBit) != 0)
                    .Select(c => c.name + "@z" + c.transform.position.z.ToString("F0") + "/near" + c.nearClipPlane + "/far" + c.farClipPlane + "/ortho" + c.orthographic));
                var sorting = canvas ? canvas.name + " " + canvas.renderMode + " cam=" + (canvas.worldCamera ? canvas.worldCamera.name : "none") +
                    " sort=" + canvas.sortingLayerName + "/" + canvas.sortingOrder + " override=" + canvas.overrideSorting : "none";
                Debug.Log($"[PortDiag] ui '{cr.name}' active={cr.gameObject.activeInHierarchy} enabled={Prop(img, "enabled")} cull={cr.cull} " +
                          $"alpha={cr.GetInheritedAlpha():F2} color={Prop(img, "color")} sprite={(sprite ? $"{sprite.name} tex={(sprite.texture ? sprite.texture.name : "null")}" : "null")} " +
                          $"shader={(mat ? $"{mat.shader.name} ok={mat.shader.isSupported}" : "null")} corners={corners[0]}..{corners[2]} " +
                          $"canvas={sorting} depth={cr.absoluteDepth} " +
                          $"layer={LayerMask.LayerToName(cr.gameObject.layer)} z={cr.transform.position.z:F1} scale={cr.transform.lossyScale} " +
                          $"seenBy=[{seenBy}]");
            }
            Debug.Log($"[PortDiag] ui sample {pass + 1}/{passes} end");
            if (pass + 1 < passes) yield return new WaitForSeconds(5f);
            }

            // Player trail and whatever draws right around it (the white square).
            var trail = FindObjectsOfType<LineRenderer>().FirstOrDefault(l => l.sharedMaterial && l.sharedMaterial.shader.name == "Tomes/Player Trail");
            if (trail)
            {
                var mpb = new MaterialPropertyBlock();
                trail.GetPropertyBlock(mpb);
                Debug.Log($"[PortDiag] trail '{trail.name}' on={trail.enabled} pts={trail.positionCount} TrailColor={mpb.GetColor("_TrailColor")} Opacity={mpb.GetFloat("_Opacity")} " +
                          $"tex={Tex(trail.sharedMaterial)} mode={trail.textureMode}");
                var pt = trail.GetComponentsInParent<MonoBehaviour>(true).Concat(trail.transform.root.GetComponentsInChildren<MonoBehaviour>(true))
                              .FirstOrDefault(b => b && b.GetType().Name == "PlayerTrail");
                object F(string n) => pt?.GetType().GetField(n, System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance)?.GetValue(pt);
                var glow = F("_glowRenderer") as SpriteRenderer;
                Debug.Log($"[PortDiag] PlayerTrail trailColor={F("_trailColor")} glowColor={F("_glowColor")} glow={(glow ? $"{glow.enabled}/{glow.gameObject.activeInHierarchy} color={glow.color} sprite={(glow.sprite ? glow.sprite.name : "null")} shader={glow.sharedMaterial?.shader.name} ok={glow.sharedMaterial?.shader.isSupported}" : "null")}");
                var cam = Camera.allCameras.FirstOrDefault(c => c.name == "Game Camera");
                var acd = cam ? cam.GetComponents<Component>().FirstOrDefault(c => c.GetType().Name == "UniversalAdditionalCameraData") : null;
                var rp = UnityEngine.Rendering.GraphicsSettings.currentRenderPipeline;
                Debug.Log($"[PortDiag] post: camHDR={(cam ? cam.allowHDR : false)} assetHDR={Prop(rp, "supportsHDR")} post={Prop(acd, "renderPostProcessing")} " +
                          $"grading={Prop(rp, "colorGradingMode")} R11G11B10={SystemInfo.IsFormatSupported(UnityEngine.Experimental.Rendering.GraphicsFormat.B10G11R11_UFloatPack32, UnityEngine.Experimental.Rendering.FormatUsage.Render)}");
                foreach (var v in FindObjectsOfType<Behaviour>().Where(b => b.GetType().Name == "Volume" && b.isActiveAndEnabled))
                {
                    var prof = v.GetType().GetProperty("sharedProfile")?.GetValue(v);
                    var comps = prof?.GetType().GetField("components")?.GetValue(prof) as System.Collections.IEnumerable;
                    Debug.Log($"[PortDiag] volume '{v.name}' global={Prop(v, "isGlobal")} weight={Prop(v, "weight")} effects=" +
                              string.Join(",", (comps?.Cast<object>() ?? Enumerable.Empty<object>()).Select(c => $"{c.GetType().Name}:{Prop(c, "active")}")));
                }
                var root = trail.transform.root;
                foreach (var r in root.GetComponentsInChildren<Renderer>().Where(r => r.enabled && !(r is SpriteRenderer)))
                    Debug.Log($"[PortDiag] player renderer '{r.name}' {r.GetType().Name} shader={(r.sharedMaterial ? r.sharedMaterial.shader.name : "null")} " +
                              $"ok={(r.sharedMaterial ? r.sharedMaterial.shader.isSupported : false)} tex={Tex(r.sharedMaterial)}");
            }

            // Bone-skinned sprites (hanging keys/bundles stretch on device).
            var skins = FindObjectsOfType<Behaviour>().Where(b => b.GetType().Name == "SpriteSkin").ToList();
            if (skins.Count > 0)
                Debug.Log($"[PortDiag] SpriteSkin count={skins.Count} enabled={skins.Count(s => s.isActiveAndEnabled)} first=" +
                          string.Join(", ", skins.Take(5).Select(s => $"{s.name}(bones={(s.GetType().GetProperty("boneTransforms")?.GetValue(s) as Transform[])?.Length})")));
        }
    }
}
