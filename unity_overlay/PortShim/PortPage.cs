// Base of our title-Settings pages (Save Files, On-Screen Controls). Each is a copy of the game's Options page
// (SavesShim.NewPage: copied, moved into the menu's scene) driving that page's own plain list rows with our texts.
// No game option rows are copied: a copied On/Off row kept menu art alive across levels (2026-12-11).
using System.Linq;
using Dlala.Tomes.PauseUI;
using Dlala.Tomes.Services;
using Dlala.Tomes.UI;
using TMPro;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.Localization;

namespace PortShim
{
    public abstract class PortPage : PauseMenuPageUI
    {
        protected UIVerticalList _list;
        protected GenericMenuAudio _audio;
        protected readonly string[] _infos = new string[5];
        readonly LocalizedString[] _rows = Enumerable.Range(0, 5).Select(_ => SavesShim.NewText("")).ToArray();
        TMP_Text _info;
        TextStyle _rowStyle, _bodyStyle;
        ConfigurableUIInputFooter _footer;
        UIInputFooterElementMap[] _footerMap;

        protected abstract PauseMenuPageId Id { get; }
        protected abstract void OnPressed(int row);
        protected virtual void OnLeftRight(int row, int step) { }
        protected virtual void OnBack() => ChangePage(PauseMenuPageId.Options);

        public void Take(OptionsPausePageUI src, GenericMenuAudio audio)
        {
            _applicationServices = SavesShim.Get<ServiceCollection>(src, "_applicationServices");
            _canvas = SavesShim.Get<Canvas>(src, "_canvas");
            _list = SavesShim.Get<UIVerticalList>(src, "_verticalList");
            _info = SavesShim.Get<TMP_Text>(src, "_infoText");
            _rowStyle = SavesShim.Get<TextStyle>(src, "_heavyLabelStyle");
            _bodyStyle = SavesShim.Get<TextStyle>(src, "_bodyStyle");
            _footer = SavesShim.Get<ConfigurableUIInputFooter>(src, "_inputFooter");
            _footerMap = SavesShim.Get<UIInputFooterElementMap[]>(src, "_inputFooterMap");
            _audio = audio; // the original page's, already connected to the game's audio
        }

        public override void Initialise(IPauseMenuManager controller)
        {
            _controller = controller;
            _pageId = Id;
            SavesShim.EnsureRows(_list, _rows.Length);
            _list.Initialise(OnPressed, _ => { });
            _canvas.enabled = false;
        }

        public override void Destroy() { }

        public override void Activate()
        {
            _canvas.enabled = true;
            if (_footer != null) _footer.Configure(_footerMap);
        }

        public override void Deactivate()
        {
            _canvas.enabled = false;
            _list.Cleanup();
        }

        protected override void SyncToDevice(in InputDevice device)
        {
            if (_footer != null) _footer.Configure(device, _footerMap);
        }

        public override void ManualUpdate(float deltaTime) => _list.ManualUpdate(Time.unscaledTime, deltaTime);

        public override void ChangePage(PauseMenuPageId newPage) => _controller.ChangePage(newPage);

        public override void OnInput(PauseMenuInputAction input)
        {
            switch (input)
            {
                case PauseMenuInputAction.Up:
                case PauseMenuInputAction.Down:
                    _list.OnInput(input == PauseMenuInputAction.Up ? UIListInputAction.Up : UIListInputAction.Down);
                    SetInfo(_infos[_list.CurrentItemIndex]);
                    _audio?.OnMenuTick();
                    break;
                case PauseMenuInputAction.Left:
                case PauseMenuInputAction.Right:
                    OnLeftRight(_list.CurrentItemIndex, input == PauseMenuInputAction.Right ? 1 : -1);
                    break;
                case PauseMenuInputAction.Confirm:
                    _list.OnInput(UIListInputAction.Confirm); // -> OnPressed(row)
                    break;
                case PauseMenuInputAction.Back:
                    _audio?.OnPreviousMenu();
                    OnBack();
                    break;
            }
        }

        // The page's rows (plain list rows, our texts) and the help line; `select` is the highlighted row.
        protected void Draw(string[] rows, int select, string info)
        {
            for (int i = 0; i < _list.Count; i++) // the copied list may have more rows than we use
            {
                var item = _list.GetItemAtIndex(i);
                if (i >= rows.Length) { SavesShim.Show(item, false); continue; }
                SavesShim.Show(item, true);
                SavesShim.SetText(_rows[i], rows[i]);
                _list.ConfigureOptionAtIndex(i, _rows[i], _rowStyle);
            }
            _list.FitToContent();
            _list.Deactivate();
            _list.Activate(Mathf.Clamp(select, 0, rows.Length - 1));
            SetInfo(info);
        }

        protected void SetInfo(string text)
        {
            if (_info == null) return;
            if (_bodyStyle != null) _bodyStyle.ApplyTo(_info);
            _info.SetText(text);
        }
    }
}
