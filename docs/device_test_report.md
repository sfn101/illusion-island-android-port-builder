# Device test report

Copy this section once per test run.

## Run: <date> — <device> — profile `<profile>` — build <git sha / APK name>

| Field | Value |
|---|---|
| Device / SoC / GPU / RAM | e.g. RG505 / Unisoc T618 / Mali-G52 MC2 / 4 GB |
| Android / API | e.g. 12 / 31 |
| Graphics API | GLES3 / Vulkan |
| APK size / install size | |

| Check | Pass? | Notes (logcat lines, FPS, PSS MB) |
|---|---|---|
| Launches past splash | | |
| Main menu renders (no pink materials) | | |
| Menu text readable at 960×544 | | |
| Controller input works (D-pad, sticks, A/B/X/Y, Start) | | |
| Music + SFX play | | |
| Cutscene video plays | | |
| New game → first area playable | | |
| Save, quit, reload → progress kept | | |
| 30 min play without crash / OOM kill | | |
| Memory (`adb shell dumpsys meminfo <pkg>` TOTAL PSS) | | |
| FPS (average / worst area) | | |

Logs: `adb logcat -s Unity AkSoundEngine AndroidRuntime DEBUG > run.log`
