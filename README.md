# Hand Gesture Controlled Mouse Pro

Control your Windows PC with your hand and your voice. The app watches your webcam, finds your hand with
MediaPipe, and turns gestures into mouse movement, clicks and scrolling. Optional voice commands add clicks,
scrolling, opening a few apps and controlling the app itself. Your physical mouse and keyboard keep working
the whole time.

> **Verification status (please read).** The code is covered by ~330 automated tests that use fake cameras,
> microphones and windows. Those tests prove the logic, the safety rules and the error handling. They do **not**
> prove that the real webcam, MediaPipe on a real hand, PyAutoGUI, the CustomTkinter window, your microphone or
> Google speech recognition behave the same way. That part can only be checked on your PC with
> [`docs/MANUAL_TEST_CHECKLIST.md`](docs/MANUAL_TEST_CHECKLIST.md). Until you have run it, treat gesture feel,
> the window layout and the voice features as **untested on real hardware**.

## Contents
1. [Features](#features)
2. [What you need](#what-you-need)
3. [Installation (Windows)](#installation-windows)
4. [First run: a safe walk-through](#first-run-a-safe-walk-through)
5. [The dashboard](#the-dashboard)
6. [Gesture guide](#gesture-guide)
7. [Voice commands](#voice-commands)
8. [Calibration](#calibration)
9. [Settings reference](#settings-reference)
10. [Command-line options](#command-line-options)
11. [Safety](#safety)
12. [Troubleshooting](#troubleshooting)
13. [How it is built](#how-it-is-built)
14. [Testing](#testing)
15. [Known limitations](#known-limitations)
16. [Privacy](#privacy)

## Features
* **Cursor control** with your index fingertip: adjustable sensitivity, smoothing and jitter reduction, and a
  calibrated screen area.
* **Left click, right click and double click** by pinching. Exactly one click per pinch, with a cooldown and
  protection against repeated or accidental clicks (including when tracking briefly loses your hand).
* **Scrolling** with two raised fingers; adjustable speed.
* **Open palm pauses** cursor control; **a closed fist held briefly turns control off and on**.
* **Voice commands** (opt-in): clicks, scrolling, open/close Notepad, Calculator, Paint and File Explorer,
  start/stop tracking, pause/resume control, quit.
* **Dashboard** with live webcam preview and all 21 hand landmarks, status tiles, gesture and voice settings,
  application launcher, illustrated help, and a guided **calibration** screen.
* **Test mode** that recognizes gestures and voice commands but never moves or clicks the real mouse and never
  opens apps.
* **Safety:** the PyAutoGUI failsafe is always on, a fist or the Pause button stops control instantly, and
  spoken words are never executed as commands (only a fixed list of phrases and four apps are allowed).

## What you need
* Windows 10 or 11, 64-bit.
* **Python 3.11, 64-bit** (from python.org). Install it with the "tcl/tk and IDLE" option ticked and, ideally,
  "Add python.exe to PATH".
* A webcam. Good, even lighting on your hand helps a lot.
* Optional, for voice: a microphone, PyAudio (installed by `requirements.txt`) and an internet connection.

## Installation (Windows)
Open **Command Prompt** (or PowerShell) in the project folder and run these four commands:

```
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

What they do: the first creates a private "virtual environment" (a folder named `.venv` that holds this
project's libraries so they cannot clash with anything else on your PC); the second switches your window to use
it (the prompt starts with `(.venv)`); the third installs the libraries; the fourth starts the app.
You only create the environment once. Next time, open a prompt in the folder, run
`.venv\Scripts\activate`, then `python main.py`.

**Shortcut:** double-click `setup.bat` once, then `run.bat` whenever you want to start. They run the same
commands. (`run.bat --test-mode` passes options through.)

**Check your setup before the first run:**

```
python main.py --check --camera
```

It reports PASS / WARN / FAIL for Python, the virtual environment, every library, your screen, microphone,
the gesture engine, the hand-tracking model and the webcam. Fix any FAIL first (see
[Troubleshooting](#troubleshooting)).

**Why these library versions?** `requirements.txt` pins `mediapipe==0.10.21` (the version that still includes
the simple built-in hand model) and keeps `numpy` below 2 and `opencv-python` below 4.12 so they work together.
If you install a newer MediaPipe anyway, the app falls back to MediaPipe's newer interface, which needs the model
file `assets/models/hand_landmarker.task` (the error message tells you where to download it).

## First run: a safe walk-through
1. Start in test mode: `python main.py --test-mode`. A "TEST MODE" label shows in the sidebar.
2. Open **Home** and press **Start Tracking**. The Webcam tile should say "Connected".
3. Open **Live tracking**. You should see yourself (mirrored) with a skeleton on your hand. Try each gesture
   from the [Gesture guide](#gesture-guide) and watch the "Detected gesture" label.
4. Open **Calibration** and follow the five steps (see [Calibration](#calibration)).
5. Only when gestures are recognized reliably, close the app and start normally with `python main.py`
   (test mode off) with your physical mouse within reach.
6. Stop control at any time: hold a fist, press **Pause**, press **Stop Tracking**, or push the physical mouse
   into the top-left corner of the screen (failsafe).

## The dashboard
| Page | What it does |
|---|---|
| **Home** | Status tiles (webcam, hand detection, mouse control, voice, current gesture), Start Tracking, Stop Tracking, Pause / Resume. |
| **Live tracking** | Webcam preview with the 21 landmarks (thumb and index tips highlighted), detected gesture, tracking confidence, cursor status, FPS and camera messages. |
| **Calibration** | Guided setup of your cursor area and sensitivity. The real mouse does not move. |
| **Gesture settings** | Test mode switch, per-gesture on/off switches, sliders (sensitivity, smoothing, click cooldown, scroll speed, pinch distance, fist hold time), double-click gesture, camera picker, Save and Reset. |
| **Voice settings** | Enable voice, microphone and language pickers, Start/Stop listening, listening status, command history, list of phrases. |
| **Apps** | Buttons to open and close Notepad, Calculator, Paint and File Explorer. |
| **Help** | An illustration and plain instructions for every gesture, voice commands, safety notes and the version. |

Changes on the Gesture settings page apply immediately. Press **Save settings** to keep them for the next run.

## Gesture guide
Sit about an arm's length from the camera, use **one hand**, keep it fully in view with the fingers pointing up,
and light it evenly (a window or lamp in front of you, not behind). The view is mirrored like a mirror: move
your hand right and the cursor moves right.

| Action | How to do it | Notes |
|---|---|---|
| **Move the cursor** | Raise your index finger; keep the middle finger down. | The cursor follows your index fingertip within your calibrated area. |
| **Left click** | Touch thumb and index fingertips together, then release. | One click per pinch, even if you hold it. The click lands where the cursor was just before you pinched, because bending your finger moves the fingertip. |
| **Right click** | Touch thumb and middle fingertip together with your index finger curled. | With index and middle both raised it counts as scroll instead, so the two never clash. |
| **Double click** | Touch thumb and ring fingertip together. | Switch to thumb + pinky in Gesture settings if that is easier. Voice "double click" always works too. |
| **Scroll** | Raise index and middle fingers, keep ring and pinky down, then move your hand up (scroll up) or down (scroll down). | Speed is the "Scroll speed" slider. A tiny movement is ignored so a resting hand does not scroll. |
| **Pause** | Show an open palm with all four fingers up. | The cursor stops until you point or pinch again. |
| **Control off / on** | Make a closed fist and hold it about 0.6 seconds. | Works even when control is off (that is how you turn it back on). The hold time is adjustable. |

Anti-accident rules built in: a gesture must be seen for two frames before it counts; one click per pinch;
a click cooldown (default 350 ms) shared by all click types; a pinch that follows another pinch without
releasing is ignored; a hand that disappears for a moment does not repeat a click; and when several gestures
could match, the order is pinch, then fist, then open palm, then scroll, then move.

**Tuning tips:** if a pinch is hard to register, raise **Pinch distance**; if it triggers by accident, lower it.
If the cursor shakes, raise **Smoothing**. If you have to move your hand too far, run **Calibration** with a
smaller area or raise **Sensitivity**.

## Voice commands
Voice is **off by default**. Turn it on in **Voice settings** (or press **Start listening**). Only these exact
phrases work (capitals, punctuation and the words "please", "the" and "now" are ignored):

| Group | Phrases |
|---|---|
| Mouse | `left click`, `right click`, `double click`, `scroll up`, `scroll down` |
| Applications | `open notepad` / `close notepad`, `open calculator` / `close calculator`, `open paint` / `close paint`, `open file explorer` / `close file explorer`. Alternative wordings: `open note pad`, `close note pad`, `open explorer`, `close explorer` |
| System | `start tracking`, `stop tracking`, `pause control`, `resume control`, `quit application` (also `quit app`, `exit application`) |

Anything else is shown in the history as "not a supported command" and ignored. **Spoken text is never run as
a command**; it can only select one of the phrases above, and applications are limited to the four listed.
Notepad and Paint receive a normal close request so they can still ask "save changes?"; closing File Explorer
closes folder windows only and never the Windows desktop.

For accents choose a **Language** in Voice settings (for example English (India) = `en-IN`).
Speech recognition uses Google's free web service: see [Privacy](#privacy).

## Calibration
Calibration teaches the app which part of the camera's view should cover your whole screen, so you never have
to stretch to the edge of the picture. Open **Calibration** and press **Start calibration**:

1. **Position your hand.** Hold one hand up, steady, at a comfortable distance (the hint says "closer" or
   "farther" if needed).
2. **Top-left corner.** Point at the top-left of the area you want to use and hold still for a second.
3. **Bottom-right corner.** Point at the bottom-right of that area and hold still.
4. **Sensitivity.** Adjust the slider and press Continue.
5. **Test.** Reach the five targets on the on-screen virtual screen. The real mouse does not move.

Press **Save calibration** to store the area and sensitivity (it applies immediately). Cancel, or leaving the
page, changes nothing. If your two corners are too close together the app asks you to try again.

## Settings reference
Settings live in `%APPDATA%\HandGestureMousePro\settings.json` and are created when you press Save. Most are
set from the dashboard; you can also edit the file (invalid values are repaired to safe defaults, and the
failsafe can never be turned off). Delete the file to reset everything.

| Setting | Default | Range / values | Meaning |
|---|---|---|---|
| `camera_index` | 0 | 0-10 | Which webcam to use (also `--camera-index`). |
| `frame_width`, `frame_height` | 640, 480 | 320-1920, 240-1080 | Requested camera resolution. Lower is faster. |
| `min_detection_confidence` | 0.7 | 0.1-1.0 | How sure MediaPipe must be to start tracking a hand. |
| `min_tracking_confidence` | 0.6 | 0.1-1.0 | How sure it must be to keep tracking. |
| `sensitivity` | 1.0 | 0.3-3.0 | How far the cursor moves for the same hand movement. |
| `smoothing` | 0.5 | 0.0-0.95 | Higher = steadier but slower cursor. |
| `region_left`, `region_top`, `region_right`, `region_bottom` | 0.15, 0.15, 0.85, 0.75 | 0-1 | The part of the camera view that maps to the whole screen (set by Calibration). |
| `click_cooldown_ms` | 350 | 100-2000 | Minimum time between clicks. |
| `scroll_speed` | 5 | 1-20 | Scroll amount per hand movement (also the step for voice "scroll up/down"). |
| `pinch_threshold` | 0.35 | 0.1-0.8 | How close thumb and finger must be to count as a pinch (relative to hand size). |
| `double_click_gesture` | `ring_pinch` | `ring_pinch`, `pinky_pinch` | Which finger pinches for double click. |
| `fist_hold_ms` | 600 | 200-3000 | How long to hold a fist to toggle control. |
| `gesture_enabled` | all on | move, left_click, right_click, double_click, scroll, pause, toggle | Turn individual gestures on or off. |
| `voice_enabled` | false | true / false | Voice control (off by default; audio goes to Google). |
| `microphone_index` | none | 0 or more | Which microphone; none = Windows default. |
| `voice_language` | `en-US` | e.g. `en-IN`, `en-GB` | Language for speech recognition. |
| `failsafe` | true | always true | PyAutoGUI failsafe (cannot be disabled). |
| `test_mode` | false | true / false | Never move/click the real mouse or open apps. |

## Command-line options
```
python main.py                    open the dashboard
python main.py --test-mode        open it with the real mouse and apps untouched (this run only)
python main.py --camera-index 1   use the second webcam
python main.py --check            run the environment check and exit (add --camera to test the webcam)
python main.py --verbose          more detailed logging
python main.py --version          show the version
```
Helper scripts (all safe by default and documented in their own `--help` text):
`scripts/check_environment.py`, `scripts/live_tracking_demo.py` (landmarks and gestures, never touches the
mouse), `scripts/mouse_control_demo.py` (dry run by default, `--live` to really control the mouse),
`scripts/voice_demo.py` (test mode by default, `--list-mics` lists microphones).

## Safety
* **Failsafe:** push the physical mouse into the top-left corner of the screen. Control stops and the Home
  page shows "Stopped by failsafe"; press Start Tracking to continue. Tracked cursor positions never reach that
  corner on their own.
* **Instant stops:** hold a closed fist, press Pause, press Stop Tracking, or say "pause control".
* **Test mode** lets you try everything without risk.
* The physical mouse and keyboard are never disabled or hidden.
* Only one copy of the app can run at a time, because only one program can use the webcam.
* The application list is fixed to four apps; nothing you say or type is run as a command.

## Troubleshooting
Logs are in `%APPDATA%\HandGestureMousePro\logs\app.log`. Attach that file when asking for help.

### Installation
| Problem | What to do |
|---|---|
| `py` is not recognized, or `py -3.11` says no such version | Install Python 3.11 (64-bit) from python.org and re-open the prompt. Check with `py -0` (lists installed versions). |
| PowerShell says "running scripts is disabled" when activating | Use Command Prompt instead, or run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and activate again. |
| The prompt does not start with `(.venv)` | Run `.venv\Scripts\activate` again in the project folder. |
| `pip install` fails on **PyAudio** | Upgrade pip (`python -m pip install --upgrade pip`) and make sure Python is 64-bit 3.11. If it still fails, put `#` in front of the `PyAudio` line in `requirements.txt` and run `pip install -r requirements.txt` again. Everything except voice control then works; voice shows "Unavailable". |
| `pip` cannot find `mediapipe==0.10.21` | Your Python is probably not 3.11 64-bit. Check `python --version` and `python -c "import struct; print(struct.calcsize('P')*8)"` (should print 64). |
| `ImportError: DLL load failed` when importing MediaPipe or OpenCV | Install the "Microsoft Visual C++ Redistributable (x64)" from Microsoft and try again. |
| Errors mentioning `numpy` version / `_ARRAY_API` | Make sure numpy is below 2: `pip install "numpy<2"`. |
| `No module named tkinter` | Re-run the Python installer, choose Modify, and tick "tcl/tk and IDLE". |
| `ModuleNotFoundError: customtkinter` or `PIL` | The virtual environment is not active, or the install failed. Activate it and run `pip install -r requirements.txt`. |
| `python main.py --check` shows "Hand tracking model FAIL" | Read the message: it tells you to install the pinned MediaPipe or download `hand_landmarker.task` into `assets\models\`. |

### Webcam
1. **Allow camera access in Windows:** Settings > Privacy & security > Camera. Turn on **Camera access** and
   **Let desktop apps access your camera**. Antivirus "webcam protection" features can also block it.
2. **Close other programs** using the camera (Zoom, Teams, browser tabs, the Windows Camera app).
3. **Wrong camera opens** (for example a virtual or phone camera): choose another number in Gesture settings >
   Camera, or run `python main.py --camera-index 1`.
4. **Black or frozen picture:** unplug and replug the camera, try another USB port, and check the camera's
   privacy shutter or hardware switch.
5. **Low FPS:** improve the lighting, close heavy programs, and lower `frame_width` / `frame_height` in
   `settings.json` (for example 640 x 480, the default).
6. The Webcam tile says "Reconnecting..." when the camera is unplugged; the app reconnects by itself.

### Microphone and voice
1. **Allow microphone access:** Settings > Privacy & security > Microphone. Turn on **Microphone access** and
   **Let desktop apps access your microphone**.
2. Run `python scripts\voice_demo.py --list-mics` to list microphones, then pick yours in Voice settings (or
   run the demo with `--mic <number>`).
3. In Windows Sound settings check the microphone is not muted and the input level moves when you speak.
4. **"Unavailable / Microphone support is missing":** PyAudio is not installed (see Installation).
5. **"Speech service unreachable":** voice needs an internet connection; check your network or firewall.
6. **It hears you but "not a supported command":** only the exact phrases listed above work. Say them clearly
   and pause; try your accent's language (`en-IN`, `en-GB`).
7. Voice does nothing at start? It is off by default: switch **Enable voice control** on.

### Gestures and cursor
| Problem | What to do |
|---|---|
| "No hand detected" | Better, even lighting on the hand; plain background; keep the whole hand in view, fingers up, about an arm's length away. |
| Wrong gesture detected | Open **Live tracking** and watch the label while you move slowly. Keep fingers clearly straight or clearly curled. Run `python scripts\live_tracking_demo.py --debug` and send me the numbers if it keeps misreading. |
| Clicks do not trigger | Raise **Pinch distance**; touch the fingertips firmly together. |
| Accidental clicks | Lower **Pinch distance**, raise **Click cooldown**, and keep fingers curled when moving. |
| Cursor shakes | Raise **Smoothing**; improve lighting. |
| Cursor too slow or too fast | Adjust **Sensitivity** or recalibrate. |
| Cursor lands in the wrong place | Recalibrate. With Windows display scaling above 100% report it (see Known limitations). |
| Scrolling goes the wrong way | Tell me: the direction is covered by tests but depends on your camera orientation. |
| Control stopped by itself | The fist toggled it off, or the failsafe fired. The Home page shows which; hold a fist or press Start Tracking. |

### The app
| Problem | What to do |
|---|---|
| "Already running" | Another copy is open (check the system tray / Task Manager) or a previous one did not close. |
| Window closes immediately or shows an error | Run it from a Command Prompt so you can read the message, and check `app.log`. |
| Settings behave oddly | Delete `%APPDATA%\HandGestureMousePro\settings.json` to reset to defaults. |

## How it is built
```
hand-gesture-mouse-pro/
  main.py                     entry point: logging, single-instance lock, dashboard
  config.py                   settings, validation, load/save, version
  requirements.txt
  setup.bat / run.bat         Windows shortcuts for the commands above
  core/
    hand_tracking.py          webcam thread (CameraWorker), MediaPipe wrapper (HandDetector), landmark drawing
    gesture_recognition.py    classify_pose (pure) + GestureRecognizer (debounce, cooldown, latch, fist toggle, scroll)
    mouse_controller.py       screen mapping, smoothing, PyAutoGUI / dry-run backends, clicks, scroll, failsafe
    voice_controller.py       phrase table + parser, command dispatcher, background listener
    app_controller.py         allow-listed open/close of four apps
    calibration.py            guided calibration state machine
    engine.py                 wires everything together for the dashboard
    pose_library.py           reference hand poses (help illustrations and tests)
    single_instance.py, logging_setup.py
  dashboard/                  CustomTkinter UI: main_window, home, tracking_view, calibration_view, settings,
                              voice_view, launcher_view, help_view, plus theme, widgets, icons, illustrations
  scripts/                    check_environment, live_tracking_demo, mouse_control_demo, voice_demo
  tests/                      automated tests (unittest)
  docs/MANUAL_TEST_CHECKLIST.md
  assets/                     icons folder and the optional hand model location
```
Data flow: **camera thread** (read frame, mirror, MediaPipe) -> **gesture recognizer** (stable gesture +
one-shot events) -> **mouse controller** (cursor, clicks, scroll) all run on one background thread; the
**voice thread** listens and sends allow-listed commands to the same mouse controller (protected by a lock);
the **dashboard** polls the engine about 30 times a second through a small queue, so the window stays
responsive. Everything shuts down in order when you close the window.

## Testing
```
python -m unittest discover -s tests
```
The automated suite covers gesture classification, pinch detection, click cooldown and one-click-per-pinch,
scroll direction, coordinate mapping and cursor smoothing, calibration, invalid and malicious voice phrases,
the app allow-list, the engine with a fake camera (including unplugging it), failsafe, shutdown and resource
cleanup, the dashboard against a stand-in window toolkit, and random/stress inputs. A test-mode backend
(`DryRunBackend`) records actions without touching the real mouse. The suite also scans the code to make sure
nothing runs shell commands and no placeholder functions remain.

What it cannot cover is listed in [`docs/MANUAL_TEST_CHECKLIST.md`](docs/MANUAL_TEST_CHECKLIST.md): real hand
tracking, real mouse control, the real window, voice with a real microphone, and opening/closing real apps.

## Known limitations
* **Not yet verified on real hardware** (see the status note at the top).
* The cursor maps to the **primary monitor** only.
* Windows display scaling above 100% and very high-DPI screens are untested; the cursor could land slightly off.
* The thresholds for gestures, the scroll gain and the click-aim correction are estimates; you may need to tune
  **Pinch distance**, **Smoothing** and **Sensitivity**.
* One hand only. Fast movement or poor light can drop tracking for a moment (the app tolerates short dropouts).
* Voice needs internet and sends audio to Google; accuracy depends on your microphone and accent.
* The commands used to close Calculator, Paint and File Explorer windows use standard Windows tools but have not
  been tried on your Windows version.
* No sleep/idle detection: stop tracking or close the app when you are done.

## Privacy
* Camera frames are processed on your PC and are never saved or sent anywhere.
* **Voice:** when you switch voice control on, microphone audio is sent to Google's speech-recognition web
  service to be turned into text. Leave it off if you do not want that.
* Settings and logs stay in `%APPDATA%\HandGestureMousePro\`. Logs contain technical messages and recognized
  voice phrases, never camera images.
