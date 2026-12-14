# First phone test

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:99bc60a3121c91f6a6780ce36c2453925364a7c533e89f23570b0b994487c4c0 -->

One sitting with the N8 should answer every open M0 question in [PLAN.md](../PLAN.md):

- Does the `.sis` install and start?
- Can the phone speak HTTPS to the relay (S6, which decides D8)?
- Which sound format plays for 30 minutes without dropouts, and how quickly does the test tone restart (S1, which decides D4)?
- Do the volume and headset keys reach the app (S3)?

The app has a **Phone test** page for this (Settings → Phone test). It doesn't need Spotify: the relay streams a test tone instead. At the end the page sends its results to the relay, which saves them on the computer.

Allow about **1½ hours**, most of it leaving the tone playing. Keep the phone on the charger for the 30-minute runs, except as noted in step 5.

## Before you start (on the Mac)

1. Install the tools the relay uses. `ffmpeg` is needed for the MP3 and AAC tests:

   ```bash
   brew install ffmpeg librespot
   ```

2. Start the relay and leave its window open. It prints the address the phone will use, such as `https://192.168.1.20:8801`.

   ```bash
   cd relay && uv run --python 3.13 python -m symspot_relay
   ```

3. Open a second terminal at the repository root. Get the newest `.sis`. Only builds newer than v0.3.0-b20 have the Phone test page:

   ```bash
   tools/fetch-sis.sh
   ```

4. Open <http://127.0.0.1:8800/setup> in a browser on the Mac. You'll approve the phone's pairing code there.

## On the phone

Write down what you see at each step. Anything odd goes in the **Notes** box on the test page in step 7.

### 1. Phone facts

- Dial `*#0000#` and note the firmware version.
- Note the Reborn CFW version, and whether nnproject's "System SSL patch" is installed.

### 2. Install and start

- Copy the `.sis` to the phone (USB mass storage or Bluetooth), open it from File manager, and accept the "untrusted app" question.
- Open Symspot.

If you get the **"couldn't load"** screen instead of the app, photograph it and stop there: the errors on it are what to fix first.

#### If Symspot opens and closes again by itself

1. Open `E:\Data\Symspot\startup.log` (File manager, or over USB). Each start-up step writes a line before it runs, so the last line names the step Symspot died in. Note all of it.
   - **No file at all:** Symspot's code may never have run — the phone refused to load the program, which points to a library the phone doesn't have (go to step 3) — or it ran but
     couldn't write the log: `startupStep()` gives up silently if the file won't open, and without `E:` the log goes to the temp folder instead. Check storage access and that fallback location before blaming a missing library.
   - **Last line `media keys`, `widget start` or `library`:** open Symspot once more. It now leaves that part out and should open; Settings → About says what it left out.
   - **Any other last line:** note it; that is the step to fix.
2. From the quality/spotify branch on, the release leaves the home screen widget out (it was the most likely culprit, see [docs/HARDWARE.md](../docs/HARDWARE.md#0-launch)).
3. Install the **safe** test build (`symspot-safe-sis` from the same CI run): it leaves out every native part no other app on your phone uses (home screen widget, volume/headset keys, PCM sound; it plays MP3). If the safe build opens and the release doesn't, one of those libraries is the cause. If neither opens, try `symspot-qmake-sis` (built with the Qt SDK's own tools, like Symchat): if that one opens, the custom build in `tools/symbuild.py` is at fault.

### 3. Pair

- Let the app find the relay, or type its address.
- Compare the relay key on the phone with the one on the setup page, then approve the code on the setup page.

If pairing over `https://…:8801` hangs or fails, try the plain address `http://<Mac's IP>:8800` instead and note that HTTPS failed. The test page will show why.

### 4. HTTPS (S6)

Open Settings → **Phone test** → **Test HTTPS**.

- ✓ means the phone's TLS works with the relay. Note the protocol and cipher it shows, such as `TLSv1.2, ECDHE-RSA-AES128-GCM-SHA256`.
- ✗ is a result too: it means the relay stays on the home WLAN (D8).

### 5. Sound (S1)

The tone is a soft chord that changes every 15 seconds and beeps once a minute. **Any gap or click is a dropout.** The page counts dropouts too, but your ears are the real test.

Do these runs in order, choosing the format first and then pressing **30 minutes**:

| Run | Format | During the run |
|-----|--------|----------------|
| a | **PCM** | Around minute 5, press **Skip** three times, a few seconds apart. Leave it alone for the rest. |
| b | **MP3** | Same three skips. **Listen hard around 2:15**: that's where the known Belle bug cuts MP3 streams off. |
| c | **AAC** | A **3 minutes** run is enough unless MP3 failed; then do 30 minutes. |

The **Skip** button restarts the tone stream. The reported time is the stream restart time.

For run a, unplug the charger and note the battery bars at the start and the end. That's the only battery measurement we need for now.

Optionally, during run a, walk to the far end of the house to see what a weak WLAN signal does, then come back. Say so in the notes, so those dropouts aren't counted against the format.

### 6. Keys (S3)

- With no test running, press **Vol +** and **Vol −** a few times each, then a wired or Bluetooth headset's play/pause, next and previous if you have one.
- Each counter on the page should go up. A counter that stays at 0 means that key doesn't reach the app.
- Without Spotify signed in, the app may show a toast for each press. That's expected.

### 6b. Part of the phone (S5)

Needs Spotify signed in and a song playing on the phone.

- **Widget:** hold an empty part of the home screen, choose **Add content**, and look for **Symspot**. Add it. It should show the cover, the song, the artist and the album (or *Paused*), and follow skips within a second or two. Tap it: Symspot comes to the front. Note which it shows: cover and three lines, or fewer (Settings → *On the rest of the phone* also says whether the widget is available).
- **Popups:** press the menu key to leave Symspot playing in the background, then skip from a headset or another device. A small popup with the new song should appear at the top after about 1.5 s; tapping it opens Symspot. It can be turned off in Settings.
- **Car or headset display:** if you have a Bluetooth car stereo or headset with a screen, connect it. It should show the song and artist, and the play/pause state.
- Write down anything odd (garbled accents in the widget, a blank image, no Symspot in *Add content*) in the notes.

### 7. Send the report

Type your notes (firmware, Reborn version, SSL patch, battery bars, anything you heard) and press **Send report to the relay**.

- The relay's window prints `Phone test report saved: …`, and the file is in `~/.config/symspot/diag/`.
- If sending fails, the page shows the report as text instead. Take a photo of it.
- The top of the page has a **Summary** (one line per test, numbers only): a photo of it is enough.
- Next to each saved report the relay writes a `.md` file with table rows for
  [docs/HARDWARE.md](../docs/HARDWARE.md). They quote what was measured; you decide pass or fail and copy them
  into the matching rows (SNI, ciphers, interruptions, battery and frame rows are filled by hand).

## Optional: music files on the phone

This needs no relay. Copy a few MP3s to the phone first (USB mass storage, for example into `E:\Music`); one album with an embedded cover helps.

1. **Library → On this phone** (or **Play music on this phone** on the first screen). The list fills in the background: note how long the first scan takes and how many songs it finds.
2. Tap a song. Check: it plays, the cover shows, the bar moves, **Next**, **Previous** and seeking work, and the next song starts by itself.
3. Press the side volume keys and the headset button, take a call or set an alarm (it should pause), and try shuffle and repeat.
4. Note any song that is missing, shows the wrong title, or won't play.

## Optional: real Spotify

If there's time, finish setting up on the setup page (your Spotify app, sign in, approve the phone player). Then play something on **N8** for 10 minutes with the format the tone test liked best. Note anything that differs from the tone test. To compare Spotify skip latency, test each format that passed the 30-minute tone run with the same tracks and network. Measure from pressing **Next** until you hear the new track, and repeat three times per format.

## Afterwards

Tell Claude the report is in. It can read `~/.config/symspot/diag/` itself. The results decide:

- **D4 (sound format):** Choose among formats that played for 30 minutes without dropouts. If you measured Spotify skip latency, compare those times. With only the tone test, compare stream restart times. PCM is preferred on the home WLAN if it passes.
- **D8 (relay location):** if HTTPS passed with TLS 1.2, the relay can move to a server later. Otherwise it stays on the home WLAN.
- **M4:** every failed step turns into a fix.

<!-- /coderabbit-ai-generated:v1 -->

## UI harness (desktop, no phone)

`tools/uiharness/run.py` runs the real QML on Qt 6 (PySide6) against `symspot-relay --demo`, a
made-up Spotify on loopback. It screenshots every main screen into `dist/ui/` and fails on any
QML warning or error. CI runs it (`spotify / ui-tests`) and keeps the screenshots.

    cd relay && uv run --extra dev --extra ui python ../tools/uiharness/run.py --scenario main

Scenarios: `welcome` (unpaired: renders the welcome and pairing screens with fields set directly — no pairing is completed), `main` (every page), `offline` (relay
goes away). What it shows is "rendered (UI harness)": fonts, the Belle theme and Qt 4.7 differ, so
it never stands in for the N8.
