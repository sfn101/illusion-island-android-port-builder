// Save files export/import (our own feature, PM 2026-12-11). Lives in the title screen's Settings, where no save is
// loaded, so importing can never clash with a save the game holds in memory.
// - Menu: the title Settings list gets a "Save Files" entry; its page is a copy of the game's own Options list page
//   (SavesPage), so it looks like the rest of the menu. Done at runtime on the game's objects, nothing in its files.
// - Texts: the game shows list texts through LocalizedString.GetLocalizedString(); port-surgery `redirect` routes those
//   calls (PauseUI + UI dlls) through GetLocalizedString below, which answers for our own entries and passes the
//   rest through unchanged.
// - Files: Android's pickers in unity_overlay/Android/PortActivity.java; a slot is the game's own files Slot_k,
//   Progression_k, MapFog_k in persistentDataPath (same names and format as the PC version).
// - Languages: our fixed texts are translated in Translations below, by the game's current text language; anything
//   missing (and texts built at runtime, like slot details and help lines) stays English. On/Off: Japanese only (PM).
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using Dlala.Tomes.PauseUI;
using Dlala.Tomes.PlayerEngagement;
using Dlala.Tomes.UI;
using UnityEngine;
using UnityEngine.SceneManagement;
using UnityEngine.Localization;
using UnityEngine.Localization.Settings;
using Object = UnityEngine.Object;

namespace PortShim
{
    public static class SavesShim
    {
        public static readonly string[] SlotFiles = { "Slot_", "Progression_", "MapFog_" };
        static readonly List<KeyValuePair<LocalizedString, string>> Texts = new List<KeyValuePair<LocalizedString, string>>();
        static readonly LocalizedString Label = NewText("Save Files");
        static readonly LocalizedString Info = NewText("Export your saves to a folder, or import saves (also from the PC version).");
        static readonly LocalizedString TouchLabel = NewText("On-Screen Controls");
        static readonly LocalizedString TouchInfo = NewText("Touch buttons on screen: on/off, size and opacity.");

        // English -> language code (the game's locale, first two letters) -> text. Our own wording, not the game's.
        // shortcut: one Chinese column (Simplified) also used for Traditional; split it if a zh-Hant player asks.
        static readonly Dictionary<string, Dictionary<string, string>> Translations = new Dictionary<string, Dictionary<string, string>>
        {
            ["On"] = new Dictionary<string, string> { ["ja"] = "オン" },
            ["Off"] = new Dictionary<string, string> { ["ja"] = "オフ" },
            ["On-Screen Controls"] = new Dictionary<string, string> { ["fr"] = "Commandes tactiles", ["de"] = "Touch-Steuerung", ["it"] = "Comandi touch", ["es"] = "Controles táctiles", ["ja"] = "タッチ操作", ["ko"] = "터치 컨트롤", ["zh"] = "触屏控制" },
            ["On-Screen Controls Size"] = new Dictionary<string, string> { ["fr"] = "Taille des commandes tactiles", ["de"] = "Größe der Touch-Steuerung", ["it"] = "Dimensione comandi touch", ["es"] = "Tamaño de los controles táctiles", ["ja"] = "タッチ操作のサイズ", ["ko"] = "터치 컨트롤 크기", ["zh"] = "触屏控制大小" },
            ["On-Screen Controls Opacity"] = new Dictionary<string, string> { ["fr"] = "Opacité des commandes tactiles", ["de"] = "Deckkraft der Touch-Steuerung", ["it"] = "Opacità comandi touch", ["es"] = "Opacidad de los controles táctiles", ["ja"] = "タッチ操作の不透明度", ["ko"] = "터치 컨트롤 불투명도", ["zh"] = "触屏控制不透明度" },
            ["Save Files"] = new Dictionary<string, string> { ["fr"] = "Fichiers de sauvegarde", ["de"] = "Spielstände", ["it"] = "File di salvataggio", ["es"] = "Archivos de guardado", ["ja"] = "セーブデータ", ["ko"] = "저장 파일", ["zh"] = "存档文件" },
            ["Export Saves"] = new Dictionary<string, string> { ["fr"] = "Exporter les sauvegardes", ["de"] = "Spielstände exportieren", ["it"] = "Esporta salvataggi", ["es"] = "Exportar partidas", ["ja"] = "セーブデータをエクスポート", ["ko"] = "저장 파일 내보내기", ["zh"] = "导出存档" },
            ["Import Saves"] = new Dictionary<string, string> { ["fr"] = "Importer des sauvegardes", ["de"] = "Spielstände importieren", ["it"] = "Importa salvataggi", ["es"] = "Importar partidas", ["ja"] = "セーブデータをインポート", ["ko"] = "저장 파일 가져오기", ["zh"] = "导入存档" },
            ["Cancel"] = new Dictionary<string, string> { ["fr"] = "Annuler", ["de"] = "Abbrechen", ["it"] = "Annulla", ["es"] = "Cancelar", ["ja"] = "キャンセル", ["ko"] = "취소", ["zh"] = "取消" },
            ["Selected"] = new Dictionary<string, string> { ["fr"] = "Sélectionné", ["de"] = "Ausgewählt", ["it"] = "Selezionato", ["es"] = "Seleccionado", ["ja"] = "選択中", ["ko"] = "선택됨", ["zh"] = "已选择" },
            ["Empty"] = new Dictionary<string, string> { ["fr"] = "Vide", ["de"] = "Leer", ["it"] = "Vuoto", ["es"] = "Vacío", ["ja"] = "空き", ["ko"] = "비어 있음", ["zh"] = "空" },
            ["Done"] = new Dictionary<string, string> { ["fr"] = "Terminé", ["de"] = "Fertig", ["it"] = "Fatto", ["es"] = "Hecho", ["ja"] = "完了", ["ko"] = "완료", ["zh"] = "完成" },
        };

        public static string Translate(string english)
        {
            var code = LocalizationSettings.SelectedLocale?.Identifier.Code;
            if (code == null || code.Length < 2 || !Translations.TryGetValue(english, out var byLang)) return english;
            return byLang.TryGetValue(code.Substring(0, 2), out var text) ? text : english;
        }

        // ---- texts ----
        public static string GetLocalizedString(LocalizedString s)
        {
            for (int i = 0; i < Texts.Count; i++)
                if (ReferenceEquals(Texts[i].Key, s)) return Translate(Texts[i].Value); // asked on every draw: follows a language change
            return s.GetLocalizedString();
        }

        public static LocalizedString NewText(string text)
        {
            var s = new LocalizedString();
            Texts.Add(new KeyValuePair<LocalizedString, string>(s, text));
            return s;
        }

        public static void SetText(LocalizedString s, string text)
        {
            for (int i = 0; i < Texts.Count; i++)
                if (ReferenceEquals(Texts[i].Key, s)) { Texts[i] = new KeyValuePair<LocalizedString, string>(s, text); return; }
        }

        // ---- menu patch ----
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Install()
        {
            var go = new GameObject("PortSavesBridge"); // Java answers by this name; must stay active
            Object.DontDestroyOnLoad(go);
            go.AddComponent<SavesBridge>();
        }

        // port-surgery `redirect`: the title Settings screen opens its pages through here. We add our entry only now,
        // when the menu's sprite atlases are loaded. Copying menu UI earlier (while returning from a level) made its
        // images ask for atlases before the game had reloaded them; the game ignores such early requests and Unity
        // does not ask again, so menu art stayed white or garbled (MuMu, 2026-12-11; old build on RG505 was clean).
        public static void ActivatePage(PauseMenuPageUI page)
        {
            if (page is OptionsPausePageUI)
                try
                {
                    var menu = Object.FindObjectsOfType<MainMenuSettingsUI>()
                        .FirstOrDefault(m => Get<PauseMenuPageUI[]>(m, "_pages").Contains(page));
                    if (menu != null) Patch(menu);
                }
                catch (Exception e) { Debug.LogError("[PortSaves] menu patch failed: " + e); }
            page.Activate();
        }

        // Our entries at the end of the title Settings list: On-Screen Controls, then Save Files. Each page is a copy of
        // the Options page (same look), moved into the menu's scene so it dies with the menu.
        static void Patch(MainMenuSettingsUI menu)
        {
            var options = Get<PauseMenuPageUI[]>(menu, "_pages").OfType<OptionsPausePageUI>().FirstOrDefault();
            if (options == null || Get<PauseMenuPageUI[]>(menu, "_pages").Any(p => p is SavesPage)) return;
            var entries = new List<(PauseMenuPageId page, LocalizedString label, LocalizedString info)>();
            NewPage<TouchPage>(menu, options);
            entries.Add((TouchPage.PageId, TouchLabel, TouchInfo));
            var saves = NewPage<SavesPage>(menu, options);
            entries.Add((SavesPage.PageId, Label, Info));

            // The Options list gets our entries; only this menu's copy of the list asset.
            var nav = Get<PageNavigationMenu>(options, "_pageNavigationOptions");
            var mine = Object.Instantiate(nav);
            var added = entries.Select(x =>
            {
                var entry = new PageNavigationMenu.PageNavigationOption();
                Set(entry, "_destinationPage", x.page);
                Set(entry, "_optionText", x.label);
                Set(entry, "_infoText", x.info);
                return entry;
            });
            Set(mine, "_options", Get<PageNavigationMenu.PageNavigationOption[]>(nav, "_options").Concat(added).ToArray());
            Set(options, "_pageNavigationOptions", mine);
            var list = Get<UIVerticalList>(options, "_verticalList");
            EnsureRows(list, mine.Count);
            list.Initialise(options.OnListItemSelected, options.OnListItemValueChanged);
            for (int i = 0; i < mine.Count; i++) Show(list.GetItemAtIndex(i), true);
            list.FitToContent();
            Debug.Log($"[PortSaves] {entries.Count} entries added to the title Settings ({mine.Count} entries, {list.Count} rows; " +
                      $"pages in scene '{saves.gameObject.scene.name}', menu in '{menu.gameObject.scene.name}')");
        }

        static T NewPage<T>(MainMenuSettingsUI menu, OptionsPausePageUI options) where T : PortPage
        {
            var copy = Object.Instantiate(options.gameObject, options.transform.parent);
            copy.name = "Port" + typeof(T).Name;
            // The copy must die with the menu's scene. Unity put it in the always-loaded scene, so it outlived every
            // level and kept old menu sprites alive with freed atlas textures -> white/garbled menu art (MuMu 2026-12-11).
            if (copy.scene != menu.gameObject.scene)
            {
                copy.transform.SetParent(null, false);
                SceneManager.MoveGameObjectToScene(copy, menu.gameObject.scene);
            }
            var src = copy.GetComponent<OptionsPausePageUI>();
            var page = copy.AddComponent<T>();
            page.Take(src, Get<GenericMenuAudio>(options, "_menuAudio"));
            Object.DestroyImmediate(src);
            Set(menu, "_pages", Get<PauseMenuPageUI[]>(menu, "_pages").Concat(new PauseMenuPageUI[] { page }).ToArray());
            page.Initialise(menu);
            return page;
        }

        // The list has a fixed set of rows; copy the last row if it needs more.
        public static void EnsureRows(UIVerticalList list, int count)
        {
            var rows = Get<UIVerticalListItem[]>(list, "_options");
            if (rows.Length >= count) return;
            var content = Get<Component>(list, "_verticalLayoutGroup").transform;
            var row = rows[rows.Length - 1].transform;
            while (row.parent != null && row.parent != content) row = row.parent;
            var all = rows.ToList();
            while (all.Count < count)
                all.Add(Object.Instantiate(row.gameObject, content).GetComponentInChildren<UIVerticalListItem>(true));
            Set(list, "_options", all.ToArray());
        }

        public static void Show(UIListItem item, bool on)
        {
            if (!on) { if (!item.IsHidden) item.HideItem(); return; }
            // No IsHidden early-out: a row cloned by EnsureRows from a hidden spare row is inactive but its
            // _isHidden (not serialized) starts false -> it stayed invisible yet selectable (MuMu 2026-12-11).
            (Get<bool>(item, "_shouldHideParent") ? item.transform.parent.gameObject : item.gameObject).SetActive(true);
            Set(item, "_isHidden", false);
        }

        // ---- reflection on the game's private (serialized) fields ----
        static FieldInfo Field(Type t, string name)
        {
            for (; t != null; t = t.BaseType)
            {
                var f = t.GetField(name, BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public);
                if (f != null) return f;
            }
            throw new MissingFieldException(name);
        }
        public static T Get<T>(object o, string name) => (T)Field(o.GetType(), name).GetValue(o);
        public static void Set(object o, string name, object value) => Field(o.GetType(), name).SetValue(o, value);

        // ---- files ----
        [Serializable]
        public class SlotInfo { public bool hasData; public string saveDate; public int progressCompletion; public float timePlayed; }

        public static string Dir => Application.persistentDataPath;

        public static SlotInfo ReadSlot(string dir, int k)
        {
            try
            {
                var path = Path.Combine(dir, "Slot_" + k);
                if (!File.Exists(path) || !File.Exists(Path.Combine(dir, "Progression_" + k))) return null;
                var s = JsonUtility.FromJson<SlotInfo>(File.ReadAllText(path));
                return s != null && s.hasData ? s : null;
            }
            catch (Exception) { return null; }
        }

        public static string Describe(SlotInfo s) =>
            s == null ? "Empty" : $"{s.progressCompletion}%  -  {s.saveDate}  -  {(int)(s.timePlayed / 3600)}h {(int)(s.timePlayed / 60) % 60:00}m";

        public static char Letter(int k) => (char)('A' + k); // the game names its slots A, B, C

        // First complete slot in an import folder: Slot_k + Progression_k (MapFog_k optional).
        public static int FindImport(string dir, out SlotInfo info)
        {
            for (int k = 0; k < 10; k++)
                if ((info = ReadSlot(dir, k)) != null && ProgressionLooksValid(Path.Combine(dir, "Progression_" + k))) return k;
            info = null;
            return -1;
        }

        static bool ProgressionLooksValid(string path)
        {
            try { var t = File.ReadAllText(path).TrimStart(); return t.StartsWith("{") && t.TrimEnd().EndsWith("}"); }
            catch (Exception) { return false; }
        }

        // Replaces slot `to` with import slot `from`. No hidden backup (PM): the confirmation step and Export cover that.
        public static void Apply(string importDir, int from, int to)
        {
            foreach (var b in SlotFiles)
            {
                var source = Path.Combine(importDir, b + from);
                var target = Path.Combine(Dir, b + to);
                if (File.Exists(source)) File.Copy(source, target + ".port", true);
                else if (File.Exists(target)) File.Delete(target); // e.g. no MapFog in the import: no stale fog
            }
            foreach (var b in SlotFiles) // swap in only after every copy succeeded
            {
                var tmp = Path.Combine(Dir, b + to) + ".port";
                if (!File.Exists(tmp)) continue;
                File.Copy(tmp, Path.Combine(Dir, b + to), true);
                File.Delete(tmp);
            }
        }

        // ---- Android pickers (PortActivity) ----
        public static bool Export(IEnumerable<int> slots) =>
            CallActivity("exportSaves", Dir, Application.productName, slots.Select(k => k.ToString()).ToArray());

        public static bool Import() => CallActivity("importSaves");

        static bool CallActivity(string method, params object[] args)
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using (var player = new AndroidJavaClass("com.unity3d.player.UnityPlayer"))
                using (var activity = player.GetStatic<AndroidJavaObject>("currentActivity"))
                    activity.Call(method, args);
                return true;
            }
            catch (Exception e) { Debug.LogError("[PortSaves] " + method + ": " + e); return false; }
#else
            return false;
#endif
        }
    }

    // Receives PortActivity's answers (UnitySendMessage) and hands them to the open Saves page.
    public class SavesBridge : MonoBehaviour
    {
        public void OnExported(string count) => SavesPage.Current?.OnExported(count);
        public void OnImportPicked(string dir) => SavesPage.Current?.OnImportPicked(dir);
        public void OnPickCancelled(string _) => SavesPage.Current?.OnMessage("Cancelled.");
        public void OnSavesError(string error) => SavesPage.Current?.OnMessage("Could not finish: " + error);
    }
}
