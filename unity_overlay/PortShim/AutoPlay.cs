// Test aid: when <persistentDataPath>/port_autoplay exists, a virtual gamepad presses South (A) every 3 s until a
// gameplay chunk scene loads, so the developer can reach a level and screenshot without the PM driving the device.
// shortcut: presses A blindly through menus (default choices), add scripted steps if a menu needs another button.
using System.Collections;
using System.IO;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using UnityEngine.SceneManagement;

namespace PortShim
{
    public class AutoPlay : MonoBehaviour
    {
        static bool _inLevel;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Install()
        {
            if (!File.Exists(Path.Combine(Application.persistentDataPath, "port_autoplay"))) return;
            SceneManager.sceneLoaded += (s, m) => { if (s.name.Contains("(Processed)")) _inLevel = true; };
            var go = new GameObject("PortAutoPlay") { hideFlags = HideFlags.HideAndDontSave };
            DontDestroyOnLoad(go);
            go.AddComponent<AutoPlay>();
            Debug.Log("[PortDiag] autoplay on");
        }

        IEnumerator Start()
        {
            var pad = InputSystem.AddDevice<Gamepad>("PortAutoPad");
            yield return new WaitForSeconds(8f);
            while (!_inLevel)
            {
                InputSystem.QueueStateEvent(pad, new GamepadState().WithButton(GamepadButton.South));
                yield return new WaitForSeconds(0.15f);
                InputSystem.QueueStateEvent(pad, new GamepadState());
                yield return new WaitForSeconds(3f);
            }
            Debug.Log("[PortDiag] autoplay reached a level");
        }
    }
}
