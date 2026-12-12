# Roadmap

## Done (relay mode, Phase 1)

- M0 scaffold, M1 read, M2 write, M3 live and unread, M4 activity / threads / search / sign-in
  flows / polish, M5 packaging and docs. See the status table in the [README](../README.md#status-honest).

## Done (direct mode, Phase 2, not yet on hardware)

- `js/direct.js` and `js/render.js` answer the relay protocol in the app; `DirectBackend.qml`,
  the Setup mode chooser with a reachability probe, Slack session headers in `pinning.h`, and the
  `image://symbslack` provider. Node tests against a fake Slack; harness `--scenario direct`.

- The picker's ~450 emoji ship inside the app as Noto pictures (`gen_emoji_pics.py`): instant,
  offline, the same in both modes.

- **Reduce animation (Lite mode)**, You tab, default on until the owner's N8 frame numbers say
  otherwise: gates the status-pill pulse, sheet slide and skeleton pulse (`client.liteMode`);
  `check_qml.sh` fails on any ungated animation. See [PERFORMANCE.md](PERFORMANCE.md).

## Next

1. **Real-Slack run** of [VERIFY-LIVE.md](VERIFY-LIVE.md), then fix what it finds.
2. **First N8 run**: the hardware list in [phone/README.md](../phone/README.md#things-that-only-hardware-can-confirm),
   especially swipe feel, the keyboard lift, background alerts and battery over a day.
3. **Direct mode on hardware** (Phase 2, [DIRECT-MODE.md](DIRECT-MODE.md)): built and wired;
   run its hardware checklist on a Reborn CFW phone. Then the WebSocket tier and photo upload.

## Open decisions for the owner (current default in brackets)

- Default look [Phone: follows Belle's light or dark theme; Dark and Light are on You > Theme].

- Home tab order, and the Unreads section on by default [on].
- Emoji in message text as images instead of grey `:shortcodes:` [text; You > Emoji in messages
  turns the bundled ones into pictures through RichText. Turn it on by default once an N8 scrolls
  a long channel smoothly with it].
- Several workspaces on one relay [one workspace].
- Photo upload on by default, given the account-flag risk [on, documented].
- Alert kinds by default [mentions, DMs and thread replies on; all activity off].
- Back on Home hides the app so alerts keep coming [hide; Exit in the menu quits].
- Direct mode as the first-launch choice when the probe reaches Slack [direct, as Symbiscord;
  `SetupPage.chooseMode`].
