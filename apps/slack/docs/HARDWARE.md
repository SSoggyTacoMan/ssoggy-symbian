# Hardware test protocol (N8)

One table; the owner fills the **N8 result** column. Agents never mark a row pass. Status words are
exact: *compile-checked* (CI `.sis` build), *rendered* (desktop UI harness, Qt 6), **not verified on N8**.

As of 2026-12-12 **no row has been run on an N8**: everything under `phone/` is compile-checked at
best. Test rig: the `.sis` from a manual `slack-build-sis.yml` run of the current branch, or a dev
build with `phone/qml` copied to `E:\\Data\\Symbslack\\qml` (see [phone/README.md](../phone/README.md)).

## Relay mode

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| S-H1 | Normal launch | Install, open | UI loads to Setup or Home | untested | | |
| S-H2 | Relay sign-in by email code | Setup → Relay, enter relay address, email code | Signed in, home lists channels/DMs | untested | | |
| S-H3 | Sign-in from a computer | Token tab → type it on a computer; open the shown `http://<wlan-ip>:<port>/` page, paste token + `d` | Phone signs in; page stops listening after one token; wrong paths stop it (miss limit) | untested | | |
| S-H4 | SSO sign-in | SSO workspace, browser flow ending on `ul-slack://…`, paste the address | Signed in | untested | | |
| S-H5 | Live chat | Open a channel, send, watch another client | Message lands; edits/deletes/reactions sync within seconds | untested | | |
| S-H6 | Incoming message latency | Message from another client while channel open | Appears within ~5 s | untested | | |
| S-H7 | Unread badges + mention ping | Get @-mentioned while on Home | Badge count, tone (`C:\\Data\\Symbslack\\sounds\\ping.wav`), vibration, discreet pop-up; tap opens the chat | untested | | |
| S-H8 | Background behaviour | Back on Home, then Exit via menu | Back hides (long-poll keeps running, still pings); Exit quits. Battery/hour unmeasured | untested | | |
| S-H9 | Swipe between channels | Flick left/right in a channel | Rubber-band to the neighbouring channel past 70 px | untested | | |
| S-H10 | Split-screen keyboard | Tap the composer | Composer lifted by `kbHeight`, not hidden | untested | | |
| S-H11 | StyledText markup | Channel with markdown/emoji-only messages | Relay's markup renders; 40 px big-emoji images draw; long channel still scrolls smoothly | untested | | |
| S-H12 | Emoji-in-messages setting | You → Appearance, on | Rows with a bundled emoji show the picture inline (RichText `<img>`); off by default still holds | untested | | |
| S-H13 | Light theme | You → Theme → Light | Pages render light; `platformInverted` flips Belle too | untested | | |
| S-H14 | Media allow list | Message with an avatar and a non-Slack image URL | Avatar draws; the non-Slack URL does not load | untested | | |
| S-H15 | Keyless multi-user relay | Run slackrelay without RELAY_KEY, two phones | Each phone gets its own secret; `POST /session` hands one out per phone | untested | | |

## Direct mode (Reborn CFW, TLS 1.2 patch)

Rows mirror [DIRECT-MODE.md](DIRECT-MODE.md#hardware-checklist-reborn-cfw-tls-12-patch).

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| S-D1 | Mode probe | Fresh install on Reborn CFW | Setup → Directly probe says the phone can reach Slack securely; no-TLS builds show the warning instead | untested | | Reborn |
| S-D2 | Direct sign-in | Email code / SSO / pasted token + `d`; restart | Still signed in after restart | untested | | Reborn |
| S-D3 | Direct browsing | Home, channel, history scroll-up | Same data as relay mode; unread matches the computer client | untested | | Reborn |
| S-D4 | Direct send/edit/delete/react | As S-H5 in direct mode | Changes visible from another client within seconds | untested | | Reborn |
| S-D5 | TLS 1.2 to slack.com | Any direct-mode call | Works on Reborn; on stock Belle the warning says to use the relay | untested | | Reborn |
| S-D6 | Direct mode pairing page | Type it on a computer in direct mode | Phone's own pair server page serves the sign-in; stops after one token | untested | | Reborn |
| S-D7 | Direct mode memory | Big workspace, open several channels | No crash; note peak heap vs the 64 MB cap | untested | | Reborn |
| S-D8 | Direct mode CPU | Idle in a busy channel | Polling cadence holds on the 680 MHz ARM11; battery/hour noted | untested | | Reborn |
