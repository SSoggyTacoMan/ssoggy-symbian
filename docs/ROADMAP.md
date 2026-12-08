# Roadmap

## Done (relay mode, Phase 1)

- M0 scaffold, M1 read, M2 write, M3 live and unread, M4 activity / threads / search / sign-in
  flows / polish, M5 packaging and docs. See the status table in the [README](../README.md#status-honest).

## Next

1. **Real-Slack run** of [VERIFY-LIVE.md](VERIFY-LIVE.md), then fix what it finds.
2. **First N8 run**: the hardware list in [phone/README.md](../phone/README.md#things-that-only-hardware-can-confirm),
   especially swipe feel, the keyboard lift, background alerts and battery over a day.
3. **Direct mode** (Phase 2, [DIRECT-MODE.md](DIRECT-MODE.md)), starting with the probe `.sis`.
4. Bundle the ~200 most used emoji PNGs in the `.sis` so the picker works offline and instantly
   (the relay serves them today).

## Open decisions for the owner (current default in brackets)

- Home tab order, and the Unreads section on by default [on].
- Emoji in message text as images instead of grey `:shortcodes:` [text; images only in
  reactions, the picker and emoji-only messages, because Qt Quick 1.1 StyledText has no inline images].
- Several workspaces on one relay [one workspace].
- Photo upload on by default, given the account-flag risk [on, documented].
- Alert kinds by default [mentions, DMs and thread replies on; all activity off].
- Back on Home hides the app so alerts keep coming [hide; Exit in the menu quits].
- Direct mode as the first-launch default once it exists [direct, as Symbiscord].
