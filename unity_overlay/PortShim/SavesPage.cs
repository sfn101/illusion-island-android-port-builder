// The "Save Files" page in the title Settings (see SavesShim, PortPage). Plain list rows:
//   Main:    Slot A-C (A selects/unselects a slot for export: gold + "Selected"), Export Saves, Import Saves
//   Target:  after picking files: which slot to replace (or Cancel)
//   Confirm: Yes, replace Slot X / Cancel  -> import, then the game re-reads its slot list (IGameSave)
using System.Linq;
using Dlala.Tomes.Application.GameSave;
using Dlala.Tomes.PauseUI;
using UnityEngine;

namespace PortShim
{
    public class SavesPage : PortPage
    {
        public static readonly PauseMenuPageId PageId = (PauseMenuPageId)100; // not one of the game's page ids
        protected override PauseMenuPageId Id => PageId;
        public static SavesPage Current;
        enum Mode { Main, Busy, Target, Confirm, Done }

        readonly bool[] _selected = new bool[3];
        SavesShim.SlotInfo[] _slots = new SavesShim.SlotInfo[3];
        Mode _mode;
        string _importDir;
        int _importSlot, _target;
        SavesShim.SlotInfo _incoming;

        public override void Activate()
        {
            Current = this;
            base.Activate();
            for (int k = 0; k < 3; k++) { _slots[k] = SavesShim.ReadSlot(SavesShim.Dir, k); _selected[k] = false; }
            Show(Mode.Main, 0, "Select the saves to export with A, or import saves from a file.");
        }

        public override void Deactivate()
        {
            if (Current == this) Current = null;
            base.Deactivate();
        }

        public override void OnInput(PauseMenuInputAction input)
        {
            if (_mode == Mode.Busy || _mode == Mode.Done) return;
            base.OnInput(input);
        }

        protected override void OnBack()
        {
            if (_mode == Mode.Main) ChangePage(PauseMenuPageId.Options);
            else Show(Mode.Main, 0, "Cancelled.");
        }

        protected override void OnPressed(int row)
        {
            switch (_mode)
            {
                case Mode.Main when row < 3:
                    if (_slots[row] == null) { SetInfo("This slot is empty."); return; }
                    _selected[row] = !_selected[row];
                    _audio?.OnConfirm();
                    Show(Mode.Main, row, _infos[row]);
                    break;
                case Mode.Main when row == 3:
                    var picked = Enumerable.Range(0, 3).Where(k => _selected[k]).ToArray();
                    if (picked.Length == 0) { SetInfo("Select at least one save first (A on a slot)."); return; }
                    Busy("Choose a folder for the save files...", SavesShim.Export(picked));
                    break;
                case Mode.Main when row == 4:
                    Busy("Choose a save .zip, or the save files Slot_N, Progression_N and MapFog_N...", SavesShim.Import());
                    break;
                case Mode.Target when row < 3:
                    _target = row;
                    Show(Mode.Confirm, 1, $"Slot {SavesShim.Letter(row)} ({SavesShim.Describe(_slots[row])}) will be replaced. This cannot be undone.");
                    break;
                case Mode.Target:
                    Show(Mode.Main, 4, "Cancelled.");
                    break;
                case Mode.Confirm when row == 0:
                    try
                    {
                        SavesShim.Apply(_importDir, _importSlot, _target);
                        // The game's own reload of its slot list (what it runs at startup): no restart needed.
                        if (_applicationServices.GetService<IGameSave>(out var gameSave)) gameSave.LoadSaveSlotsFromDisk();
                        for (int k = 0; k < 3; k++) _slots[k] = SavesShim.ReadSlot(SavesShim.Dir, k);
                        Show(Mode.Main, _target, $"Imported into Slot {SavesShim.Letter(_target)}. It is ready in Play.");
                    }
                    catch (System.Exception e)
                    {
                        Debug.LogError("[PortSaves] import failed: " + e);
                        Show(Mode.Main, 4, "Import failed, nothing was changed: " + e.Message);
                    }
                    break;
                case Mode.Confirm:
                    Show(Mode.Main, 4, "Cancelled.");
                    break;
            }
        }

        void Busy(string message, bool started)
        {
            if (!started) { SetInfo("Only available on Android."); return; }
            _mode = Mode.Busy;
            SetInfo(message);
        }

        // ---- answers from Android (SavesBridge) ----
        public void OnExported(string count) => Show(Mode.Main, 3, $"Exported {count} save file(s).");

        public void OnMessage(string message) => Show(Mode.Main, _list.CurrentItemIndex, message);

        public void OnImportPicked(string dir)
        {
            _importDir = dir;
            _importSlot = SavesShim.FindImport(dir, out _incoming);
            if (_importSlot < 0)
            {
                Show(Mode.Main, 4, "No complete save found. Pick a .zip exported by this game, or Slot_N and Progression_N " +
                                   "(MapFog_N too if you have it) from the PC save folder.");
                return;
            }
            Show(Mode.Target, 0, $"Found a save: {SavesShim.Describe(_incoming)}. Choose the slot it replaces.");
        }

        // ---- drawing ----
        string SlotRow(int k)
        {
            var text = $"Slot {SavesShim.Letter(k)}   {(_slots[k] == null ? SavesShim.Translate("Empty") : _slots[k].progressCompletion + "%")}";
            return _selected[k] ? $"<color=#FFD54A>{text}   {SavesShim.Translate("Selected")}</color>" : text; // gold + word: clear without colour too
        }

        void Show(Mode mode, int select, string info)
        {
            _mode = mode;
            string[] rows;
            switch (mode)
            {
                case Mode.Target:
                    rows = Enumerable.Range(0, 3).Select(k => $"Into Slot {SavesShim.Letter(k)}   ({SavesShim.Describe(_slots[k])})").Append("Cancel").ToArray();
                    for (int k = 0; k < 3; k++) _infos[k] = _slots[k] == null ? "This slot is empty." : "Replaces this save.";
                    _infos[3] = "Keep everything as it is.";
                    break;
                case Mode.Confirm:
                    rows = new[] { $"Yes, replace Slot {SavesShim.Letter(_target)}", "Cancel" };
                    _infos[0] = info; _infos[1] = "Keep everything as it is.";
                    break;
                case Mode.Done:
                    rows = new[] { "Done" };
                    _infos[0] = info;
                    break;
                default:
                    rows = Enumerable.Range(0, 3).Select(SlotRow).Append("Export Saves").Append("Import Saves").ToArray();
                    for (int k = 0; k < 3; k++) _infos[k] = _slots[k] == null ? "This slot is empty." : $"{SavesShim.Describe(_slots[k])}. A: select / unselect for export.";
                    _infos[3] = "Saves each selected slot as one .zip in a folder you choose.";
                    _infos[4] = "Pick a save .zip or the save files (from this game or the PC version), then the slot to replace.";
                    break;
            }
            Draw(rows, select, info);
        }
    }
}
