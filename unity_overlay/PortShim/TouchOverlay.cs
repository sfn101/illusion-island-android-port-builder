// On-screen touch controller (PM 2026-12-12): a virtual gamepad driven by touches, drawn with our own runtime-made art.
// It is a normal Input System Gamepad, so the game sees the same button messages as from a real pad. We never touch
// the game's pairing while it assigns controllers (character select clears and re-pairs every player; re-pairing from
// InputUser.onChange there left player 1 with no input, PM 2026-12-11). In menus the game pairs all pads to player 1;
// at character select our pad joins like any pad (2-4 players: one device per player, e.g. phone + TV pad). With 1
// player, once they have joined, the first press on the other device (touch or pad) adds it to player 1 too (PM).
// Hidden = the device is disabled and Update stops: off, not just invisible. Buttons from the game's own gamepad bindings
// (sharedassets1 InputActionAsset): D-pad move, A jump/confirm, B interact/back, X ability, Y camera/skip/menu extras,
// Start map/pause, LB/RB pause-menu tabs. LT/RT/Select are bound to nothing: left off (PM 2026-12-12). Shown at launch only when no physical pad is connected;
// the Controls page On/Off row overrides that for the session.
using System.Linq;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.LowLevel;
using UnityEngine.InputSystem.Users;
using Dlala.Tomes.Application.Environment;
using Dlala.Tomes.PlayerManagement;
using UnityEngine.UI;

namespace PortShim
{
    public class TouchOverlay : MonoBehaviour
    {
        public const string DeviceName = "PortTouchPad";
        static TouchOverlay _self;
        static Gamepad _pad;

        public static bool Visible
        {
            get => _self != null && _self._canvas.enabled;
            set { if (_self != null) _self.SetVisible(value); }
        }

        // Size and opacity from the Controls page, kept across launches (PlayerPrefs).
        public static readonly float[] Scales = { 0.6f, 0.7f, 0.8f, 0.9f, 1f, 1.1f, 1.25f, 1.4f, 1.6f };
        public static readonly float[] Opacities = { 0.1f, 0.2f, 0.32f, 0.45f, 0.6f, 0.8f }; // a button's alpha at rest
        public static int ScaleIndex
        {
            get => Mathf.Clamp(PlayerPrefs.GetInt("port_touch_scale", 4), 0, Scales.Length - 1);
            set { PlayerPrefs.SetInt("port_touch_scale", value); PlayerPrefs.Save(); if (_self != null) _self.Layout(); }
        }
        public static int OpacityIndex
        {
            get => Mathf.Clamp(PlayerPrefs.GetInt("port_touch_opacity", 2), 0, Opacities.Length - 1);
            set { PlayerPrefs.SetInt("port_touch_opacity", value); PlayerPrefs.Save(); if (_self != null) _self.Layout(); }
        }

        class Btn { public string Label; public GamepadButton Button; public RectTransform Rect; public Image Img; public bool Down; }

        Canvas _canvas;
        Btn[] _buttons;
        RectTransform _dpad;
        Image[] _arms; // highlight over each arm when pressed: up, right, down, left
        float _dpadRadius;
        GamepadState _sent;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Install()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            var go = new GameObject("PortTouchOverlay");
            DontDestroyOnLoad(go);
            _self = go.AddComponent<TouchOverlay>();
#endif
        }

        void Start()
        {
            _pad = InputSystem.AddDevice<Gamepad>(DeviceName);
            InputUser.listenForUnpairedDeviceActivity++; // a counter: the game's PlayerInputs use it too
            InputUser.onUnpairedDeviceUsed += (control, _) => { if (control.device is Gamepad pad) JoinPlayerOne(pad); };
            Build();
            SetVisible(false);
            Invoke(nameof(AutoShow), 1f); // let the system register already-connected pads first
        }

        void AutoShow()
        {
            var physical = Gamepad.all.Where(g => g != _pad && g.name != "PortDevPad").Select(g => g.displayName ?? g.name).ToArray();
            SetVisible(physical.Length == 0);
            Debug.Log($"[PortTouch] physical pads at launch: {(physical.Length == 0 ? "none" : string.Join(", ", physical))} -> on-screen controls {(Visible ? "on" : "off")}");
        }

        // 1 player only: add a second device to player 1 after they have joined (the game gives each player one device).
        // Runs on a press, never while the game assigns devices (character select has player 1 inactive until joined).
        static void JoinPlayerOne(InputDevice device)
        {
            if (EnvironmentManager.Services == null || !EnvironmentManager.Services.GetService<IPlayerManagerService>(out var players) || players.PlayerCount != 1) return;
            var p1 = PlayerInput.all.Where(p => p.inputIsActive && p.user.valid && p.user.pairedDevices.Count > 0).OrderBy(p => p.playerIndex).FirstOrDefault();
            if (p1 == null || p1.user.pairedDevices.Contains(device)) return;
            InputUser.PerformPairingWithDevice(device, p1.user);
            Debug.Log($"[PortTouch] {device.name} added to player 1 ({string.Join(", ", p1.user.pairedDevices.Select(d => d.name))})");
        }

        void SetVisible(bool on)
        {
            if (!on) Send(new GamepadState()); // never leave a button held
            if (on) InputSystem.EnableDevice(_pad); else InputSystem.DisableDevice(_pad);
            _canvas.enabled = on;
            enabled = on; // no Update while off
        }

        void Build()
        {
            _canvas = gameObject.AddComponent<Canvas>();
            _canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            _canvas.sortingOrder = 32000;
            gameObject.AddComponent<GraphicRaycaster>(); // our buttons take the touch, not the menu item under them
            Layout();
        }

        // ---- layout: sizes in mm from the screen's DPI, clamped to the screen height (RG505 5.4" 960x544 up to tablets),
        // times the player's Size; rebuilt only when a setting changes.
        void Layout()
        {
            foreach (Transform child in transform) Destroy(child.gameObject);
            Idle = Opacities[OpacityIndex];
            Pressed = Mathf.Min(1f, Idle + 0.38f);

            float W = Screen.width, H = Screen.height;
            float mm = (Screen.dpi > 0 ? Screen.dpi : 160f) / 25.4f;
            float S(float millis, float maxOfHeight) => Mathf.Min(millis * mm, maxOfHeight * H);
            float m = 0.035f * H;
            if (_round == null) { _round = RoundSprite(); _plus = PlusSprite(); } // made once, reused on every relayout
            var round = _round;
            float shrink = 0.78f * Scales[ScaleIndex]; // 0.78: PM 2026-12-11, 20-25% smaller than the first version

            // Solid plus D-pad bottom left; a brighter arm shows the pressed direction
            _dpadRadius = S(15f, 0.2f) * shrink;
            _dpad = Rect("D-pad", new Vector2(m + _dpadRadius, m + _dpadRadius + 0.04f * H), new Vector2(_dpadRadius * 2, _dpadRadius * 2));
            var plus = _dpad.gameObject.AddComponent<Image>();
            plus.sprite = _plus;
            plus.color = new Color(1, 1, 1, Idle);
            var arm = new Vector2(_dpadRadius * 2 / 3f, _dpadRadius);
            _arms = new Image[4];
            for (int i = 0; i < 4; i++)
            {
                var a = Rect("Arm" + i, Vector2.zero, arm * 0.9f, _dpad);
                a.localRotation = Quaternion.Euler(0, 0, -90f * i);
                a.anchoredPosition = Quaternion.Euler(0, 0, -90f * i) * new Vector2(0, _dpadRadius / 2);
                _arms[i] = a.gameObject.AddComponent<Image>();
                _arms[i].color = Color.clear;
            }

            // Every button one size. A/B/X/Y diamond bottom right (Xbox positions), LB/RB top corners, Start top middle.
            float r = S(6.2f, 0.085f) * shrink, gap = r * 2.1f, d = r * 2;
            var c = new Vector2(W - m - gap - r, m + gap + r);
            _buttons = new[]
            {
                Make("A", GamepadButton.South, c + new Vector2(0, -gap), d, round),
                Make("B", GamepadButton.East, c + new Vector2(gap, 0), d, round),
                Make("X", GamepadButton.West, c + new Vector2(-gap, 0), d, round),
                Make("Y", GamepadButton.North, c + new Vector2(0, gap), d, round),
                Make("LB", GamepadButton.LeftShoulder, new Vector2(m + r, H - m - r), d, round),
                Make("RB", GamepadButton.RightShoulder, new Vector2(W - m - r, H - m - r), d, round),
                Make("START", GamepadButton.Start, new Vector2(W / 2, H - m - r), d, round),
            };
        }

        Btn Make(string label, GamepadButton b, Vector2 at, float size, Sprite round)
        {
            var r = Rect(label, at, new Vector2(size, size));
            return new Btn { Label = label, Button = b, Rect = r, Img = Paint(r, round, label) };
        }

        RectTransform Rect(string name, Vector2 at, Vector2 size, Transform parent = null)
        {
            var r = new GameObject(name, typeof(RectTransform)).GetComponent<RectTransform>();
            r.SetParent(parent ? parent : transform, false);
            r.anchorMin = r.anchorMax = parent ? new Vector2(0.5f, 0.5f) : Vector2.zero;
            r.sizeDelta = size;
            r.anchoredPosition = at;
            return r;
        }

        static Image Paint(RectTransform r, Sprite round, string label)
        {
            var img = r.gameObject.AddComponent<Image>();
            img.sprite = round;
            img.color = new Color(1, 1, 1, Idle);
            if (label == null) return img;
            var t = new GameObject("Label", typeof(RectTransform)).AddComponent<Text>();
            t.rectTransform.SetParent(r, false);
            t.rectTransform.anchorMin = Vector2.zero; t.rectTransform.anchorMax = Vector2.one; t.rectTransform.sizeDelta = Vector2.zero;
            t.font = Resources.GetBuiltinResource<Font>("Arial.ttf");
            t.fontStyle = FontStyle.Bold;
            t.alignment = TextAnchor.MiddleCenter;
            t.resizeTextForBestFit = true; t.resizeTextMinSize = 6; t.resizeTextMaxSize = 200;
            t.color = new Color(0.1f, 0.1f, 0.15f, Mathf.Min(0.9f, Idle * 2.6f)); // the letters fade with the buttons
            t.text = label;
            t.raycastTarget = false;
            return img;
        }

        static float Idle = 0.32f, Pressed = 0.7f;
        static Sprite _round, _plus;

        // White disc with a soft rim, made at runtime (no game art).
        static Sprite RoundSprite()
        {
            const int n = 128; float rad = n / 2f - 1;
            var tex = new Texture2D(n, n, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp };
            var px = new Color32[n * n];
            for (int y = 0; y < n; y++)
                for (int x = 0; x < n; x++)
                {
                    float d = Mathf.Sqrt((x - n / 2f + 0.5f) * (x - n / 2f + 0.5f) + (y - n / 2f + 0.5f) * (y - n / 2f + 0.5f));
                    float a = Mathf.Clamp01(rad - d);                     // anti-aliased edge
                    float rim = d > rad - 6 ? 1f : 0.55f;                 // brighter rim, see-through middle
                    px[y * n + x] = new Color32(255, 255, 255, (byte)(255 * a * rim));
                }
            tex.SetPixels32(px);
            tex.Apply(false, true);
            return Sprite.Create(tex, new Rect(0, 0, n, n), new Vector2(0.5f, 0.5f));
        }

        // Solid plus: two crossing bars (each a third of the size wide) with softly rounded outer corners, bright rim.
        static Sprite PlusSprite()
        {
            const int n = 192; float h = n / 2f, w = n / 6f, corner = n * 0.04f;
            float Box(float x, float y, float bx, float by) // signed distance to a rounded box (negative inside)
            {
                float qx = Mathf.Abs(x) - bx + corner, qy = Mathf.Abs(y) - by + corner;
                return new Vector2(Mathf.Max(qx, 0), Mathf.Max(qy, 0)).magnitude + Mathf.Min(Mathf.Max(qx, qy), 0) - corner;
            }
            var tex = new Texture2D(n, n, TextureFormat.RGBA32, false) { wrapMode = TextureWrapMode.Clamp };
            var px = new Color32[n * n];
            for (int y = 0; y < n; y++)
                for (int x = 0; x < n; x++)
                {
                    float fx = x - h + 0.5f, fy = y - h + 0.5f;
                    float sd = Mathf.Min(Box(fx, fy, w, h - 1), Box(fx, fy, h - 1, w));
                    float a = Mathf.Clamp01(-sd), rim = sd > -6 ? 1f : 0.55f;
                    px[y * n + x] = new Color32(255, 255, 255, (byte)(255 * a * rim));
                }
            tex.SetPixels32(px);
            tex.Apply(false, true);
            return Sprite.Create(tex, new Rect(0, 0, n, n), new Vector2(0.5f, 0.5f));
        }

        // ---- input: read touches, send a pad state only when it changes
        void Update()
        {
            var ts = Touchscreen.current;
            var state = new GamepadState();
            foreach (var b in _buttons) b.Down = false;
            int dir = -1;
            if (ts != null)
                foreach (var touch in ts.touches)
                {
                    if (!touch.press.isPressed) continue;
                    var p = touch.position.ReadValue();
                    var d = p - (Vector2)_dpad.position;
                    if (d.magnitude < _dpadRadius * 1.35f)
                    {
                        if (d.magnitude > _dpadRadius * 0.2f) dir = Mathf.RoundToInt(Mathf.Repeat(Mathf.Atan2(d.x, d.y) * Mathf.Rad2Deg, 360f) / 45f) % 8; // 0=up, clockwise
                        continue;
                    }
                    foreach (var b in _buttons)
                        if (Hit(b.Rect, p)) { b.Down = true; break; }
                }
            foreach (var b in _buttons)
            {
                if (b.Down) state = state.WithButton(b.Button);
                b.Img.color = new Color(1, 1, 1, b.Down ? Pressed : Idle);
            }
            bool up = dir == 7 || dir == 0 || dir == 1, right = dir >= 1 && dir <= 3, down = dir >= 3 && dir <= 5, left = dir >= 5 && dir <= 7;
            if (up) state = state.WithButton(GamepadButton.DpadUp);
            if (right) state = state.WithButton(GamepadButton.DpadRight);
            if (down) state = state.WithButton(GamepadButton.DpadDown);
            if (left) state = state.WithButton(GamepadButton.DpadLeft);
            var on = new[] { up, right, down, left };
            for (int i = 0; i < 4; i++) _arms[i].color = new Color(1, 1, 1, on[i] ? Pressed - Idle : 0);
            if (state.buttons != _sent.buttons)
            {
                if (_sent.buttons == 0) JoinPlayerOne(_pad); // only on a new press, so the check costs nothing per frame
                Send(state);
            }
        }

        static bool Hit(RectTransform r, Vector2 p)
        {
            var size = r.sizeDelta * 1.15f; // a little slop around each button
            var c = (Vector2)r.position;
            return Mathf.Abs(p.x - c.x) <= size.x / 2 && Mathf.Abs(p.y - c.y) <= size.y / 2;
        }

        void Send(GamepadState s)
        {
            _sent = s;
            if (_pad != null) InputSystem.QueueStateEvent(_pad, s);
        }
    }
}
