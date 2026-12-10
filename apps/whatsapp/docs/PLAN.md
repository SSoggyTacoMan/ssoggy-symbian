# Symbian WhatsApp client — build plan

Status (2026-12-04): M1–M4 code complete and tested off-device; device test pending. Draft v2 (2026-12-03). This plan builds on the brief in `symbian-whatsapp.md` and changes parts of it. Each change from the brief is marked **⚑**, with the reason.

### What changed in v2
- **Phone firmware is Reborn CFW** (N8/E7), not Delight. TLS 1.2 support is *not confirmed*: the `symbuzzer/reborncfw` repo is the CFW's online-services bridge and says nothing about TLS, Qt or install patches. We test it on the device in M0b. If it works, the phone talks HTTPS.
- **Linking happens on the phone itself**, the way third-party WhatsApp clients (e.g. on Wear OS) do it: either the phone shows a **QR** to scan, or you choose **"Link with phone number"** and it shows a code to type into WhatsApp. No browser step any more.
- **Public GitHub repo; GitHub Actions builds the `.sis` on a Windows runner** with the original Qt SDK toolchain. This replaces the private repo, GHCR image and Linux container.
- **Belle design language** throughout (§4).
- **Media playback**: voice notes and audio play on the phone (the relay converts them to formats Symbian can play), plus full-screen images.

---

## 1. Decisions

| Area | Decision | Why |
|---|---|---|
| WhatsApp connection | **Linked device run by a self-hosted gateway (OpenWA)**, not the WhatsApp protocol on the phone | See "Why not on the phone" below. To the user it feels the same: scan a QR or enter a code, and it's your real account. |
| Gateway engine | ~~whatsapp-web.js~~ **Baileys** since the compose file switched (`ENGINE_TYPE=${ENGINE_TYPE:-baileys}`, no browser, far less RAM). whatsapp-web.js stays selectable. | Only wwebjs gives live chat history and read receipts in OpenWA. Baileys returns 501 for both. Cost: ~300–500 MB RAM per linked account. `ENGINE_TYPE` is global. |
| Relay | **Python 3.12 + FastAPI + SQLite + Pillow + ffmpeg**, one process | Small and readable. Long-poll is cheap. Pillow shrinks images, and ffmpeg converts voice notes into formats the phone can play. |
| Phone client | **Qt Quick 1.1 + Qt Quick Components for Symbian 1.1**, thin C++ shell | Native Belle widgets come for free. All UI and logic are QML/JS. C++ handles only headers, audio, vibration and notifications. |
| Build | **Public GitHub repo + Actions on `windows-2022` (x64)**, using the Qt SDK 1.2.1 Symbian toolchain (Belle target, GCCE) | The Windows toolchain is the one Nokia shipped and supported, so there are fewer surprises than with the experimental Linux route. The SDK is downloaded during the build and never committed (§7). Pin `windows-2022` rather than `windows-latest`, so the runner image doesn't change under us. |
| Name & branding | **Neutral app name** (*Symchat*, formerly the working title *"Belle Chat"*) with a note saying *"unofficial client for WhatsApp"*. No WhatsApp logo or name in the app title. | The repo is public. Using WhatsApp's name or logo invites takedowns and looks like an impersonation. |
| Fallback | XMPP back end, **only after asking you** | Unchanged from the brief. |

### Why not run WhatsApp on the phone itself?
A Wear OS–style client that talks to WhatsApp directly needs the whole linked-device protocol on the phone: Noise handshake over a TLS 1.2+ WebSocket, the Signal protocol (per-contact and per-group encryption sessions), protobufs, app-state sync and media encryption. The maintained open-source implementations are Go (whatsmeow), JS (Baileys) and Rust, and none of them runs on Symbian. Porting one to Symbian C++ would take months, break whenever WhatsApp changes something, and amount to the protocol reverse-engineering the brief rules out. It would also make the 680 MHz phone do all the crypto. The gateway gives the **same experience** (QR or phone number, your real account, live messages), and only the heavy lifting moves to your server.

### ⚑ Deviations from the brief
1. **`GET /media?url=` → `GET /media/{message_id}`.** No arbitrary-URL proxy (SSRF) and no way to reach other users' media.
2. **Pairing happens on the phone** (replaces the browser step). The QR is drawn on the Symbian screen, and you scan it with your modern phone. Or you choose "phone number", type your number, and the Symbian phone shows an 8-character code to enter in WhatsApp → Linked devices → *Link with phone number instead*. OpenWA supports both (`/qr` and `/pairing-code`).
3. **Background long-poll stays on by default.** There's no push on Symbian, so notifications need it. A settings toggle turns it off. Polling stops on Exit, not on hide.
4. **No endpoint can message a new number.** Only chats that already exist can be messaged. This is the strongest anti-spam rule we have.
5. **UI hot-reload in dev**: the shell loads QML from the relay, so UI work never waits on a CI build.
6. **CI builds; the relay hands out the app.** A tagged build → `gh run download` → the relay serves `/dl/app.sis`. The phone and friends install from that link.
7. **HTTPS if the phone can do it.** If the M0b test shows TLS 1.2 with modern cipher suites, the relay is served over HTTPS (a local CA or Caddy), so keys stop crossing the WLAN in plain text. Otherwise plain HTTP on the LAN, as in the brief. Either way the gateway stays LAN-only; exposing it beyond the home network would be a separate decision for you.

---

## 2. Architecture

```mermaid
flowchart LR
  subgraph modern["Your modern phone"]
    wa[WhatsApp] -- "scan QR shown on N8<br/>or type pairing code" --> acct[(Your WA account)]
  end
  acct <--> openwa["OpenWA (Docker)<br/>127.0.0.1:2785 only<br/>engine: whatsapp-web.js"]
  openwa -- "webhooks (HMAC) → localhost" --> relay
  relay -- "REST + operator key" --> openwa
  relay["Relay (FastAPI)<br/>LAN only<br/>keys · limits · SQLite cache<br/>JPEG downscale · audio→AAC · long-poll"]
  relay -- "HTTPS if TLS 1.2 works, else HTTP<br/>X-Api-Key header" --> n8["Symbian client (QML, Belle UI)"]
  gh["Public GitHub repo<br/>Actions: windows-2022 + Qt SDK 1.2.1"] -- ".sis via gh run download" --> relay
  relay -- "/dl/app.sis" --> n8
```

**Exposure rules:** OpenWA binds `127.0.0.1`. The relay binds the LAN interface only. No port-forward. No secrets in the repo (`.env` and keys stay on the server).

### Data flow
- **Inbound:** webhook (`message.received`, `message.ack`, `session.status`) → HMAC check → `events(seq, session_id, kind, payload)` plus `messages` / `chats` updated → long-polls for that session wake up.
- **Phone:** `GET /events?since=<seq>` returns at once, or after 25 s with `[]`. The phone saves `seq`, so a dropped connection never loses messages.
- **History:** one chat at a time, when it's opened (≤50 messages), then cached. No bulk sync.

---

## 3. Phone ⇄ relay API (v1)

All endpoints except `/health` and `/dl*` need `X-Api-Key`. Every query is filtered by `key → session_id`. Compact JSON, epoch-seconds timestamps.

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | `{ok, version, tls}`, no auth. |
| GET | `/me` | `{name, state: ready\|linking\|unlinked, last_seq}`. |
| POST | `/link/start` `{method: "qr"}` or `{method: "phone", phone: "31612345678"}` | Starts or restarts the OpenWA session. With `phone`, returns `{code: "ABCD-EFGH"}`. |
| GET | `/link/qr.png` | Current QR as PNG, sized for 360 px wide, black on white with a quiet zone. It changes every ~20 s, and the phone re-fetches it. |
| GET | `/chats` | `[{id, name, initials, snippet, ts, unread, muted}]`. |
| GET | `/messages?chat=&before=&limit=` | Pages backwards. `limit` ≤50. Each message has `type: text\|image\|audio\|sticker\|other`. |
| POST | `/messages` `{chat, text, client_id}` | Idempotent by `client_id`. Returns `202`, or `429 {retry_after, reason}`. |
| POST | `/chats/{id}/read`, `/chats/{id}/mute` | Local per-user state. |
| DELETE | `/messages/{id}` | Delete for me (relay cache). |
| GET | `/media/{id}?w=320` | Image or sticker → JPEG/PNG, longest edge ≤ `w` (320 inline, 640 full-screen). |
| GET | `/media/{id}/audio` | Voice note or audio → AAC-LC in `.m4a` (mono, 32 kbps), cached. WhatsApp voice notes are Opus, which Symbian can't play *(Opus support on Belle unverified, probably absent)*. |
| GET | `/events?since=` | Long-poll ≤25 s. Kinds: `msg`, `ack`, `session`, `chat`. |
| GET | `/dl`, `/dl/app.sis` | No auth, LAN only. Install page plus the latest build. |

**Admin CLI** (`relay/admin.py`): `issue <name>` (prints the key once), `revoke`, `list`, `strikes`, `unlink`.

### Rate limits (per key)
Minimum 3 s between sends. Token bucket of 5, refilling 1 per 12 s. 60 per hour, 300 per day. Existing chats only. A 429 says how long to wait; coming back before that wait is over is a strike. Three strikes in 10 min trigger a 15-minute cool-down.

> Done: `check_send_allowed(history, now) -> Decision` in `relay/belle_relay/limits.py` (3 s gap, bucket of 5, 60/h, 300/day, strikes → 15 min cool-down).

---

## 4. Phone client — Belle design language

### Belle rules we follow
- **Native components only for the frame:** `Window`, `StatusBar` (Belle top bar, so the pull-down shade works), `PageStack`, bottom `ToolBar` with `ToolButton`s using the stock `toolbar-back` / `toolbar-add` / `toolbar-menu` icons, `Menu` (Options) and `ContextMenu` (long-press) as the standard Belle pop-ups, `ListItem` / `ListItemText`, `ScrollDecorator`, `BusyIndicator`, `TextField` / `TextArea`, `QueryDialog`.
- **Theme colours, not hard-coded ones:** backgrounds, text and highlights come from `platformStyle`, so the user's Belle theme (dark or light) applies. **WhatsApp green is used only for outgoing bubbles, unread badges and the send button.**
- **Belle shape and motion:** flat surfaces, thin separators, theme highlight on press, the system font (Nokia Pure) at platform sizes, and native `PageStack` transitions. Back is always bottom-left. Options are always bottom-right.
- **Touch:** 48 px minimum targets. Primary actions sit in the bottom toolbar, within thumb reach.

### Screens
1. **Welcome:** relay address + key → *Test connection* → tick (shows 🔒 if HTTPS).
2. **Link your account:** two tabs (Belle `TabBar`).
   - *QR code*: big QR, a hint *"WhatsApp → Settings → Linked devices → Link a device"*, auto-refresh.
   - *Phone number*: number field → shows the 8-character code in large type, with the hint *"…→ Link with phone number instead"*.
   It moves on by itself when `/me` reports `ready`.
3. **Chat list:** `ListItem` rows (initials avatar in a colour hashed from the chat id, name, snippet, time, green unread badge, mute icon). Long-press → ContextMenu: Mark read · Mute · Delete. Toolbar: Options (Settings, Re-link, About).
4. **Conversation:** grouped bubbles, date separators, unread divider. Ticks: 🕓 → ✓ → ✓✓ → blue ✓✓. Long-press → Copy · Delete for me · Reply (if time allows).
   - **Image bubble:** thumbnail with a placeholder; tap opens the full-screen viewer (640 px, pinch-zoom with `Flickable` + `PinchArea`).
   - **Voice-note bubble:** play/pause, a progress bar and the duration. The first tap downloads the file and caches it; after that it plays instantly. Only one plays at a time, and playback stops when you leave the chat.
5. **Composer:** pinned to the bottom. Drafts are saved per chat on every change, so they survive WLAN drops and restarts.
6. **Banners:** *Reconnecting…* pill · *Account unlinked — tap to link again* (goes back to screen 2) · inline *Slow down — sending in 4 s* on a 429, with auto-retry.

### Performance rules
History capped at 100 messages in memory, older pages on scroll-up · flat delegates, plain text · async images with a disk cache · optimistic send with reconcile by `client_id` · no network wait on the UI thread · `cacheBuffer` tuned on the device.

### C++ shell (≈250 lines)
- `QDeclarativeView` + **`QDeclarativeNetworkAccessManagerFactory`**, which adds `X-Api-Key` to every request to the relay host. That way QML `Image` sources (media, QR) and XHR are authenticated without ever putting the key in a URL.
- `AudioCache`: downloads `/media/{id}/audio` to the app's private folder, then plays the local file with QtMultimediaKit. The native player can't send our header, so it never streams from the relay.
- `Platform`: `vibrate()`, `playTone()`, `notify()` (discreet popup), `appActive`.
- Dev mode: loads QML from `https://relay/dev/qml/`, or `http://` when TLS isn't available.

---

## 5. Repo layout (public)

```
belle-chat/
  docs/PLAN.md
  gateway/                docker-compose for OpenWA, .env.example (no secrets)
  relay/                  FastAPI app, admin CLI, limits, media/audio conversion, tests
  client/shell/           C++ host (.pro, .pkg, NAM factory, AudioCache, Platform)
  client/qml/             all UI
  ci/                     PowerShell: fetch SDK parts from pinned mirrors + SHA-256 check, unpack
  .github/workflows/
    build-sis.yml         runs-on: windows-2022 · cache SDK · qmake + make + createpackage · upload .sis
    relay-tests.yml       ubuntu · pytest incl. isolation suite
  LICENSE                 (suggest MIT or GPL-3.0; your call)
  README.md               unofficial-client notice, ⚠ ban-risk warning, setup, linking, install
```

---

## 6. Milestones

The riskiest unknowns are tested first: **does OpenWA work with your account**, **can Actions build a `.sis`**, and **what can the phone actually do** (TLS, Qt version, installs).

| # | Goal | Done when |
|---|---|---|
| **M0a** | OpenWA running, your number linked | `curl` to `send-text` reaches your other phone. History returns your real chats. Linking with a pairing code also tested. |
| **M0b** | Windows CI + device probe | The public repo exists. `build-sis.yml` builds a probe `.sis`, the phone installs it from `/dl`, and the probe reports: Qt version, whether `https://www.howsmyssl.com/a/check` loads and which TLS version it reports, and whether unsigned or self-signed installs work. |
| **M1** | Linking + read path | QR and phone-number linking work on the phone. Chat list and history are real. *(Wow moment.)* |
| **M2** | Live + send | Two-way chat. 429 hint works. Drafts survive WLAN drops. Background notifications work. |
| **M3** | Media + polish + friend #2 | Images and the viewer work. Voice notes play. Stickers show. Friend #2 links their own account. The isolation suite passes. HTTPS on if M0b allowed it. |
| **M4** | Ship | A tag → release `.sis` (QML in qrc) → `/dl`. README complete. |

### Isolation test suite (M3, CI)
For keys A and B, test every endpoint including errors: B asking for A's chats, messages, media, audio, `events?since=0`, delete, mute and send → **404** (not 403). A's events never reach B's long-poll. A revoked key is cut off at once, including any open long-poll. `/link/*` for B never touches A's session.

---

## 7. Risks

| Risk | Mitigation |
|---|---|
| ~~Qt SDK 1.2.1 on Actions is unproven.~~ **Solved 2026-12-04:** `ci/carve7z.py` carves the installer's 7z payloads (no GUI); the Belle add-on supplies the full `SymbianSR1Qt474` target; only the `Symbian\tools` payloads (GCCE 4.4.1, Perl 5.8.9, SBS 2.17) are taken from the installer. First probe `.sis` built green. I found Actions builds for S60 3rd Edition (`1lifedo1thing/symbian-helloworld`, using `hpnkv/symbian-platform`), but none for Qt SDK 1.2.1 on Windows. | Don't run the GUI installer. Unpack the SDK's component archives with 7-Zip in `ci/`, then call `qmake` + `make` + `createpackage` directly. The old toolchain may need Perl and ActivePython of a specific era *(to be found out in M0b)*. Plan B: a self-hosted Windows VM runner. Plan C: the experimental Linux toolchain. |
| **SDK licence in a public repo** | Download the SDK at build time from pinned mirrors. Never commit it, never republish it as an image or release asset. `actions/cache` keeps it between runs, and cache entries can't be downloaded publicly. Only our source and our `.sis` are public. |
| SDK mirrors vanish | Pin SHA-256 checksums. Keep an offline copy on your server. If a mirror dies, point `ci/` at another one. |
| TLS 1.2 not actually available to Qt apps | M0b probe decides. If not, fall back to plain HTTP on WPA2/3 WLAN, documented in the README. |
| Device Qt is 4.7.4 rather than 4.8 | Qt Quick 1.1 and Components 1.1 run on both. The M0b probe reports it. |
| Opus / WebP not playable on the phone | The relay converts: Opus → AAC `.m4a`, WebP stickers → PNG. |
| Trademark trouble with a public repo | Neutral name, "unofficial" notice, no WhatsApp logo. |
| A number gets restricted by WhatsApp | Strict limits, existing chats only, lazy history, a clear warning before anyone joins. OpenWA can't reverse a ban. |
| wwebjs breaks after a WhatsApp Web change | Pin the OpenWA image tag and update on purpose. Baileys as plan B (no live history or receipts). |
| Battery drain from the background poll | Toggle in settings. 25 s long-poll, backing off to 60 s when idle. |

## 8. Open questions for you
1. Server: OS, free RAM, Docker? (~500 MB per linked account.)
2. Exact phone model (`*#0000#`): N8 or E7? And does Reborn allow unsigned `.sis` installs?
3. Relay LAN address (`relay.lan`, or a static IP?).
4. GitHub account to own the **public** repo, the app name (now *Symchat*), and the licence (MIT or GPL-3.0)?
5. "Playback": I read it as voice-note and audio playback plus live messages. Did you also mean video? (Possible later: the relay converts to 360p H.264, which the N8 plays well.)
