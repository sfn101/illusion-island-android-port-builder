// "On-Screen Controls" page in the title Settings (PM 2026-12-11): On/Off, Size, Opacity of the touch overlay as
// plain rows "<name>   <value>". Left/Right or A changes the highlighted value; Size and Opacity are kept (PlayerPrefs).
using Dlala.Tomes.PauseUI;

namespace PortShim
{
    public class TouchPage : PortPage
    {
        public static readonly PauseMenuPageId PageId = (PauseMenuPageId)101; // not one of the game's page ids
        protected override PauseMenuPageId Id => PageId;

        public override void Activate()
        {
            base.Activate();
            Redraw(0);
        }

        protected override void OnPressed(int row) => OnLeftRight(row, 1);

        protected override void OnLeftRight(int row, int step)
        {
            if (row == 0) TouchOverlay.Visible = !TouchOverlay.Visible;
            else if (row == 1) TouchOverlay.ScaleIndex = Step(TouchOverlay.ScaleIndex, step, TouchOverlay.Scales.Length);
            else if (row == 2) TouchOverlay.OpacityIndex = Step(TouchOverlay.OpacityIndex, step, TouchOverlay.Opacities.Length);
            else return;
            _audio?.OnMenuTick();
            Redraw(row);
        }

        static int Step(int i, int step, int count) => UnityEngine.Mathf.Clamp(i + step, 0, count - 1); // stops at the ends

        void Redraw(int select)
        {
            string T(string s) => SavesShim.Translate(s);
            var rows = new[]
            {
                $"{T("On-Screen Controls")}   {T(TouchOverlay.Visible ? "On" : "Off")}",
                $"{T("On-Screen Controls Size")}   {TouchOverlay.Scales[TouchOverlay.ScaleIndex] * 100:0}%",
                $"{T("On-Screen Controls Opacity")}   {TouchOverlay.Opacities[TouchOverlay.OpacityIndex] * 100:0}%",
            };
            _infos[0] = "Touch buttons on screen. Off at launch when a controller is connected.";
            _infos[1] = "Left/Right: size of the touch buttons. Kept for next time.";
            _infos[2] = "Left/Right: how solid the touch buttons are. Kept for next time.";
            Draw(rows, select, _infos[select]);
        }
    }
}
