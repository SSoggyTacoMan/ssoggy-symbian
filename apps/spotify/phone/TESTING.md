# First phone test

One sitting with the N8 should answer every open M0 question in [PLAN.md](../PLAN.md):

- Does the `.sis` install and start?
- Can the phone speak HTTPS to the relay (S6, which decides D8)?
- Which sound format plays for 30 minutes without dropouts, and how fast does a skip come through (S1, which decides D4)?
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

3. Get the newest `.sis`. Only builds newer than v0.3.0-b20 have the Phone test page:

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

For run a, unplug the charger and note the battery bars at the start and the end. That's the only battery measurement we need for now.

Optionally, during run a, walk to the far end of the house to see what a weak WLAN signal does, then come back. Say so in the notes, so those dropouts aren't counted against the format.

### 6. Keys (S3)

- With no test running, press **Vol +** and **Vol −** a few times each, then a wired or Bluetooth headset's play/pause, next and previous if you have one.
- Each counter on the page should go up. A counter that stays at 0 means that key doesn't reach the app.
- Without Spotify signed in, the app may show a toast for each press. That's expected.

### 7. Send the report

Type your notes (firmware, Reborn version, SSL patch, battery bars, anything you heard) and press **Send report to the relay**.

- The relay's window prints `Phone test report saved: …`, and the file is in `~/.config/symspot/diag/`.
- If sending fails, the page shows the report as text instead. Take a photo of it.

## Optional: real Spotify

If there's time, finish setting up on the setup page (your Spotify app, sign in, approve the phone player). Then play something on **N8** for 10 minutes with the format the tone test liked best. Note anything that differs from the tone test.

## Afterwards

Tell Claude the report is in. It can read `~/.config/symspot/diag/` itself. The results decide:

- **D4 (sound format):** the format with no dropouts over 30 minutes and the fastest skips becomes the default. PCM is preferred on the home WLAN if it passes.
- **D8 (relay location):** if HTTPS passed with TLS 1.2, the relay can move to a server later. Otherwise it stays on the home WLAN.
- **M4:** every failed step turns into a fix.
