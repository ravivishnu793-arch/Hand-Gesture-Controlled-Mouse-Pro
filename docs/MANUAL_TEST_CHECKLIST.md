# Manual test checklist (run on your Windows PC)

The automated tests (`python -m unittest discover -s tests`) use fake cameras, microphones and windows.
They cannot tell whether the real webcam, MediaPipe, your microphone, PyAutoGUI or the CustomTkinter window
behave the same. This list covers exactly those gaps. Tick each line; for anything that fails, note the
test number, what you saw, and attach `%APPDATA%\HandGestureMousePro\logs\app.log`.

Always keep your physical mouse within reach. Start every section in **test mode**
(`python main.py --test-mode`) unless the step says "real mode".

## A. Install
- [ ] A1 `py -3.11 -m venv .venv`, activate it, `pip install -r requirements.txt` finishes without errors.
- [ ] A2 `python -m unittest discover -s tests` -> "OK" (all tests pass).
- [ ] A3 `python main.py --check --camera` -> no FAIL lines. (WARN for PyAudio/microphone is acceptable if you skip voice.)
- [ ] A4 In that output "Hand tracking model" says PASS and shows which backend loaded.

## B. Window and navigation (test mode)
- [ ] B1 `python main.py --test-mode` opens a dark window with a sidebar and a "TEST MODE" label. No error dialog or console traceback.
- [ ] B2 Every sidebar page opens: Home, Live tracking, Calibration, Gesture settings, Voice settings, Apps, Help.
- [ ] B3 Resizing and maximising the window keeps everything readable (nothing cut off at the minimum size).
- [ ] B4 Help page shows an illustration and text for each of the 7 gestures.

## C. Camera and hand tracking
- [ ] C1 Home -> Start Tracking: Webcam tile turns "Connected" within a few seconds.
- [ ] C2 Live tracking shows your mirrored image with 21 landmarks on your hand; thumb and index tips are highlighted.
- [ ] C3 Hand out of view -> "No hand detected"; back in view -> detected again within a second.
- [ ] C4 FPS shown is at least ~15. Note the number and your PC model.
- [ ] C5 Unplug the camera (USB) while tracking: tile shows "Reconnecting...". Plug it back: tracking resumes by itself.
- [ ] C6 Stop Tracking turns the camera light off.

## D. Gestures (Live tracking page, test mode, good light, hand about an arm's length away)
For each, note whether it works first time, sometimes, or never.
- [ ] D1 Point with the index finger only -> "Move cursor".
- [ ] D2 Pinch thumb + index -> "Left click"; the Home page "Last action" shows "left click" once per pinch (hold the pinch 2 s: still only one).
- [ ] D3 Pinch thumb + middle (index curled) -> "Right click".
- [ ] D4 Pinch thumb + ring finger -> "Double click".
- [ ] D5 Index + middle up, ring + pinky down -> "Scroll"; moving the hand up shows scroll up, down shows scroll down.
- [ ] D6 Open palm -> "Open palm (pause)"; mouse tile shows "Paused (open palm)".
- [ ] D7 Closed fist held ~0.6 s -> mouse tile "Off (fist)"; again -> active.
- [ ] D8 Count accidental clicks while just moving your hand around for 1 minute: ______ (target: 0).
- [ ] D9 If clicks are hard to trigger, raise **Pinch distance** in Gesture settings; if they trigger by accident, lower it. Note the value that works for you.

## E. Calibration (test mode)
- [ ] E1 Calibration -> Start: the real mouse does not move at any point.
- [ ] E2 Position step completes when your hand is steady; the hint says move closer/farther if needed.
- [ ] E3 Top-left and bottom-right capture (progress ring fills in about 1 s each).
- [ ] E4 Pointing the two corners almost on top of each other is rejected with a message.
- [ ] E5 Sensitivity slider changes how far the dot moves on the test screen.
- [ ] E6 You can reach all five targets; Save calibration shows "saved". Restart the app: the area is remembered.
- [ ] E7 Cancel, or leaving the page, changes nothing and stops the camera.

## F. Real mouse (real mode: `python main.py`, test mode off) - keep your physical mouse ready
- [ ] F1 Pointing moves the cursor in the direction your hand moves (right = right, up = up).
- [ ] F2 Cursor reaches all four corners of the screen **but you can still move it away again** (no lock-up).
- [ ] F3 Accuracy: point at a desktop icon and pinch. Does the click land on it? ______ of 10 hits.
- [ ] F4 If you use Windows display scaling above 100%, the cursor lands where your finger points (not offset).
- [ ] F5 Right click opens a context menu; double click opens a folder; scrolling scrolls a long web page the right way.
- [ ] F6 Smoothing/sensitivity sliders change the feel immediately. Note the values you prefer.
- [ ] F7 **Failsafe:** push the physical mouse into the top-left corner while tracking: control stops (Home shows "Stopped by failsafe"). Start Tracking resumes.
- [ ] F8 Pause (button) stops the cursor; Resume restores it.
- [ ] F9 Your physical keyboard and mouse work normally the whole time.

## G. Voice (switch voice on in Voice settings; needs internet)
- [ ] G1 `python scripts/voice_demo.py --list-mics` lists your microphone; pick it in Voice settings.
- [ ] G2 Status shows "Listening". Say "left click": it appears in the history as OK.
- [ ] G3 Say each: right click, double click, scroll up, scroll down.
- [ ] G4 Say each: open / close notepad, calculator, paint, file explorer. Note any that fail to **close**.
- [ ] G5 Say start tracking, stop tracking, pause control, resume control.
- [ ] G6 Say nonsense ("what's the weather"): history shows "not a supported command" and nothing happens.
- [ ] G7 Say "open notepad and delete everything": nothing opens.
- [ ] G8 Unplug the microphone while listening: a clear error appears, no crash. Switch to "en-IN" if recognition is poor with your accent.
- [ ] G9 Say "quit application": the app closes cleanly.

## H. Settings and shutdown
- [ ] H1 Change sliders and switches, press Save, restart: they are remembered. "Reset to defaults" restores them.
- [ ] H2 Disable a gesture (e.g. Scrolling): it stops working immediately.
- [ ] H3 Camera picker: choose another camera number: tracking restarts on it.
- [ ] H4 Start a second copy of the app: it refuses with "already running".
- [ ] H5 Close the window while tracking and voice are running: it closes within a few seconds and the camera light turns off.
- [ ] H6 Task Manager shows no leftover python.exe afterwards.
- [ ] H7 CPU use while tracking: ______ % (note your PC model).

## What to send me
The completed checklist (with the failures), the output of `python main.py --check --camera`, and `app.log`.
