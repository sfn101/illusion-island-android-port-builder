// Screen stays on while the game is in front (cutscenes have no input, so the device timeout paused them; PM 2026-12-12).
// Unity's own setting: Unity manages the window's keep-screen-on flag itself and cleared the one PortActivity set.
// Power button and leaving the app still turn the screen off as usual.
using UnityEngine;

namespace PortShim
{
    static class KeepAwake
    {
        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSceneLoad)]
        static void Init() => Screen.sleepTimeout = SleepTimeout.NeverSleep;
    }
}
