# Symbslack for Symbian Belle (Qt Quick 1.1)

A native-feeling QML client: Belle status bar and bottom toolbar (Back left, Options right),
Symbian Qt Quick Components, a true-black theme for the N8's AMOLED with Slack's colours used only
for Slack meanings (aubergine header, raspberry mention badges, sky-blue links and your
reactions). All networking goes to the relay ([`../relay`](../relay/README.md)); the Slack session
never reaches the phone. Direct mode is not built ([DIRECT-MODE.md](../docs/DIRECT-MODE.md)).

## What's in it

| File | What |
|---|---|
| `main.cpp` | Launcher: portrait lock, certificate pinning for the relay, the `native` helpers. Dev builds may load QML from the memory card |
| `native/` | `native`: photo listing and upload (multipart from C++), discreet popups, minimize, safe link opening |
| `qml/main.qml` | `PageStackWindow`, navigation, alerts (tone, vibration, banner, popup when hidden), clipboard |
| `qml/Client.qml` | All networking and state: bootstrap, `/events` long-poll, reconnect/backoff, outbox, drafts, models |
| `qml/HomePage.qml` | Tabs **Home** (sections, Unreads, pull to refresh), **DMs** (All / Unread), **Activity**, **You** |
| `qml/ChatPage.qml`, `MessageDelegate.qml` | A conversation: day dividers, "New" line, grouped messages, reactions, thread rows, quote cards, big emoji, typing, swipe to the next channel |
| `qml/ThreadPage.qml`, `ThreadsPage.qml` | One thread (with "Also send to #channel"); the followed-threads inbox |
| `qml/Composer.qml` | Grows to 4 lines, `@` `#` `:` suggestions, photo, drafts per conversation |
| `qml/ReactionPicker.qml` | Frequently used, categories, custom workspace emoji, search |
| `qml/SearchPage.qml`, `ChannelInfoPage.qml`, `ImageViewerPage.qml`, `PhotoPickerPage.qml` | The other screens |
| `qml/LoginPage.qml`, `SetupPage.qml` | Sign-in (Email code · SSO · Token) and the relay address |
| `qml/js/util.js` | Pure helpers: Slack `ts` compare, grouping, day labels, model flattening, ranking |
| `qml/js/emojis.js` | Bundled emoji names and categories for the picker and suggestions |
| `tests/` | `node --test 'phone/tests/*.test.mjs'` (util.js and emojis.js against demo-relay JSON) |
| `tools/check_qml.sh` | Structural check: Qt Quick 1.1 imports only, ES3 JavaScript only |
| `tools/make_icons.py` | Generates every glyph in `qml/images`; never edit those PNGs by hand |

## Check it on a computer

```bash
node --test 'phone/tests/*.test.mjs'
sh phone/tools/check_qml.sh
relay/.venv/bin/python tools/uiharness/run.py --scenario all    # needs PySide6-Essentials in relay/.venv
```

The harness runs this QML on Qt 6 with stand-ins for the Symbian components, against the demo
relay (and, for `--scenario direct`, direct mode against a fake slack.com on localhost), fails on
any QML error and writes a screenshot of every screen to `dist/ui/`. It is not the
phone: fonts, the Belle theme and Qt 4.7 quirks differ.

## Build the .sis

CI does it: run the **Build .sis** workflow (manual) on GitHub; it fetches the Symbian toolchain
at build time (the SDK is never committed) and uploads a self-signed `symbslack.sis`. By hand: Qt
SDK 1.2.1 on Windows, open `symbslack.pro`, Symbian Belle target, Release, *Create Symbian
package*. Delight / Reborn CFW's InstallServer installs unsigned packages. UID3 is `0xE51AC500`
(test range, not Symbiscord's, so both install side by side).

## The fast dev loop (no rebuilds)

Build once with `qmake CONFIG+=dev` (release builds ignore the memory card, since `E:\Data` is
writable by every app). A dev build loads the first `main.qml` it finds in:

```
E:\Data\Symbslack\qml\main.qml     (N8 mass memory)
F:\Data\Symbslack\qml\main.qml     (microSD)
C:\Data\Symbslack\qml\main.qml
```

Connect the N8 by USB (Mass Storage), copy `phone/qml` to `E:\Data\Symbslack\qml`, unplug,
launch. Delete the folder to go back to the QML inside the `.sis`.

## Things that only hardware can confirm

Nothing here has run on an N8 yet. Checked on a computer: JS unit tests, the QML structure
check, and the desktop harness (bindings, layout, every screen). Unproven until it runs on the
phone:

- **Direct mode** ([DIRECT-MODE.md](../docs/DIRECT-MODE.md#hardware-checklist-reborn-cfw-tls-12-patch)):
  TLS 1.2 to slack.com, the session headers in `pinning.h`, the `image://symbslack` provider and
  polling speed on a 680 MHz CPU. Follow its own checklist.
- **Native C++** (`native/`, `main.cpp`): only compiled by the CI `.sis` build, never run. The
  discreet popup (`CAknDiscreetPopup`) and minimize come from Symchat, where they work.
- **Background alerts**: Back on Home hides the app instead of quitting, so the long-poll keeps
  running and mentions/DMs/thread replies still ping, vibrate and pop up. Exit is in the menu.
  Battery cost over hours is unmeasured.
- **Swipe between channels** (rubber-band `Flickable`, 70 px threshold in `ChatPage.qml`) and
  the **split-screen keyboard** lift (`ChatPage.kbHeight`).
- **Tone and haptics**: `Sound.qml` plays `C:\Data\Symbslack\sounds\ping.wav`; haptics use
  QtMobility. Both sit behind `Loader`s, so a missing module only means silence.
- **`Text.StyledText`** rendering of the relay's markup, and the 40 px "big emoji" images.
- **Fonts**: Belle's Nokia Sans has no colour emoji, which is why emoji stay `:shortcodes:` (in
  grey) in message text and are images only in reactions, the picker and emoji-only messages.
- **Emoji in messages** (You > Appearance, off by default): rows with a bundled emoji use
  `Text.RichText` with `<img src="qrc:...">`. Check that the pictures show and line up with the
  text, and that a long channel still scrolls smoothly; if it does, it can become the default.
- **Light theme** (You > Theme): "Phone" guesses Belle's light themes from
  `platformStyle.colorNormalLight` being dark text, and `platformInverted` turns on the light
  style of Belle's own toolbars, menus and dialogs. Both are drawn by stand-ins in the harness.
  On the phone, check that "Phone" picks the right look under a light and a dark Belle theme,
  and that avatars' corner masks line up (the relay bakes them onto black).

## Performance notes (why the UI code looks the way it does)

- One `ListView` with plain delegates and `cacheBuffer`; about 100 messages in memory (older
  pages load as you scroll up and get trimmed when you return to the bottom).
- No `clip`, `Loader` or animations inside delegates. Images are async with fixed `sourceSize`,
  already sized and rounded by the relay. Reaction and emoji images share one small pool.
- mrkdwn, mentions, link shortening and emoji decisions happen on the relay, never in phone JS.
- Recent conversations are cached in JS (up to 8), so switching back is instant, then a quiet catch-up.
- Message lookups stop early (`Client.indexIn`): every `model.get()` builds a JS wrapper, so a
  new message is found absent after one or two reads, not a pass over the whole list. An edit event
  only sets the roles that changed, since each `setProperty` rebinds the delegate.
- Slack timestamps stay strings in JS: `qreal` is a 32-bit float on Symbian ARM.
