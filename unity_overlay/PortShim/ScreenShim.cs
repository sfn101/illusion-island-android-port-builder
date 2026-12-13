// Android stand-ins for desktop-only Unity APIs the game calls. port-surgery's `redirect` rewrites the game's calls
// to these (same signatures). Our own code; no game code here.
using UnityEngine;

namespace PortShim
{
    public static class ScreenShim
    {
        // Screen.mainWindowDisplayInfo throws NotSupportedException outside desktop players.
        public static DisplayInfo MainWindowDisplayInfo()
        {
            var r = Screen.currentResolution;
            return new DisplayInfo
            {
                width = r.width,
                height = r.height,
                refreshRate = new RefreshRate { numerator = (uint)r.refreshRate, denominator = 1 },
                workArea = new RectInt(0, 0, r.width, r.height),
                name = "Android",
            };
        }

        // The game keeps only exact 16:9 modes that fit the display; Android lists just the panel size (RG505 960x544,
        // not 16:9), so the list would be empty. Add the largest 16:9 mode that fits (960x540): Android stretches it to
        // the panel by <1% instead of shrinking a bigger frame.
        // shortcut: stretch, not letterbox; letterbox if a panel's aspect is far from 16:9.
        public static Resolution[] Resolutions()
        {
            var r = Screen.currentResolution;
            int w = Mathf.Min(r.width, r.height * 16 / 9) / 16 * 16;
            return new[] { r, new Resolution { width = w, height = w * 9 / 16, refreshRate = r.refreshRate } };
        }
    }
}
