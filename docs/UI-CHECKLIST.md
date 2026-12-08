# UI checklist: the plan's section 4 and UI lessons, item by item

What "done" means for the UI. Each row was checked against the code and the desktop harness
(`tools/uiharness/run.py --scenario all`: 55 screenshots in `dist/ui/`, 0 QML errors; the same
run with `--size 360x360 --out dist/ui-360` covers square screens, and `--theme light --out
dist/ui-light` the light theme). The
harness is not the phone: fonts, the Belle theme and Qt 4.7 differ, and **nothing here has run
on an N8**. The hardware lists in [phone/README.md](../phone/README.md#things-that-only-hardware-can-confirm)
and [DIRECT-MODE.md](DIRECT-MODE.md#hardware-checklist-reborn-cfw-tls-12-patch) close that gap.

Status: **Done**, **Differs** (built another way, with the reason), **Not built** (reason).

## Frame and theme

| Item | Status | Where / screenshot |
|---|---|---|
| Belle `PageStackWindow`, `StatusBar`, bottom `ToolBar`: Back bottom-left, Options bottom-right | Done | every page; `main-*`, `chat-*` |
| `ContextMenu` / sheets for long-press, `QueryDialog` for confirms | Done | `chat-05-message-menu`, `main-02c-dm-row-menu`, sign-out dialog |
| True-black AMOLED surfaces, Slack colours only for Slack meanings | Done | `js/theme.js` |
| Follow Belle's light theme via `platformStyle` | **Done** | You > Theme: Dark, Light or Phone (the default, which follows Belle's light themes by reading `platformStyle.colorNormalLight`). `theme.js` swaps every colour before the pages are made, and a change rebuilds them; `platformInverted` gives Belle's own toolbar, menus and dialogs the light style. Glyphs that are white on black have dark-ink `-lt` twins (`T.icon`), and avatars get light corner masks over the relay's black-baked corners. Harness: `--theme light`, and `main-10` switches theme at run time. Hardware-unverified, see [phone/README.md](../phone/README.md#things-that-only-hardware-can-confirm) |
| Touch targets ≥ 48 px, text ≥ 15 px | Done | `T.touch` 56, `T.rowH` 48, `T.fontTiny` 15 |

## Home and tabs

| Item | Status | Where / screenshot |
|---|---|---|
| Four tabs with unread badges | Done | `TabIcon.qml`; `main-01-home` |
| Sidebar sections, collapsible and remembered, mentions still shown when collapsed | Done | `Client.rebuildHomeModel`; `main-01-home` |
| *Unreads* section first (toggle in You) | Done | `main-01-home` |
| Row: glyph or avatar, bold when unread, dimmed when muted, mention pill / unread dot | Done | `HomePage.qml`, `Badge.qml` |
| Options: Search, Threads, Mark all as read, Reconnect, Connection settings, Sign out, Exit | Done | `main-05-home-menu` |
| Pull to refresh | Done | `main-04b-home-refreshing` |
| Jump-to search in the list | Done | `main-01-home` |
| Filter chips All · Unread on DMs | Done | `main-02-dms`, `main-02b-dms-unread` |
| Filter chips on the Home tab | **Differs** | The Unreads section and the jump-to field do that job without a second row of chips on a 360 px screen |
| Long-press on a conversation: Mark read/unread, Mute, Close (DMs), Copy link | Done | `main-02c-dm-row-menu` |
| Empty state per filter ("All caught up") | Done | `HomePage.qml` |
| DMs: two lines, preview, relative time, presence dot, group avatars | Done | `main-02-dms` |
| Activity: filter chips, rows by day, unread tint, long-press mark read/unread, "Older" paging | Done | `main-03-activity` |
| You: presence, pause notifications, alert kinds, text size, connection, sign out | Done | `main-04-you` |

## Chat

| Item | Status | Where / screenshot |
|---|---|---|
| Header: name, topic / members, typing text, `›` to the next channel | Done | `chat-01-general` |
| Back button shows what waits elsewhere (mentions count, or a dot for an unread DM) | Done | `ChatPage.elsewhereMentions`; `chat-01-general` |
| Grouped messages, 32 px avatars, day dividers, "New" line | Done | `chat-08-dm` |
| Mention band, reaction chips (yours tinted), "N replies" row, quote cards, link and file cards, APP tag, system rows, `(edited)` | Done | `chat-01`, `chat-02`, `chat-09-app-message` |
| Big emoji for emoji-only messages | Done | `chat-01-general` |
| Emoji inside message text drawn as pictures | **Differs** | Off by default: Qt 4.7 StyledText has no inline images, so shortcodes are greyed (`dim_shortcodes`). You > Emoji in messages turns the bundled ones into pictures: only rows holding one switch to RichText (`Client.inlineEmoji`), and emoji not in the app stay grey text. Reactions, the picker and big emoji always use pictures. Harness `chat-04b`; scrolling cost unmeasured on an N8 |
| Message long-press: quick reactions, Reply in thread, Quick reply, Copy text, Open link, Mention, Copy link, Mark unread, Edit, Delete, Retry / Discard; author and time on top; a glyph on every action | Done | `chat-05-message-menu` |
| Composer: grows to 4 lines, `@` `#` `:` suggestions, photo, drafts, Send disabled when empty | Done | `chat-06c` to `chat-06f` |
| Optimistic send: "Sending…", failed "Tap to retry", rate-limit hint, haptic tick | Done | `chat-03-sending`, `MessageDelegate.qml` |
| "N new" pill, skeleton rows, empty state, instant revisit from cache, keyboard lift, swipe between channels | Done | `chat-10-empty`, `ChatPage.qml` |
| Thread page: root on a raised card, "Also send to #channel", follow / unfollow | Done | `chat-07-thread` |
| Thread reply long-press as in the channel: Copy text, Mention, Copy link (opens the thread), Edit in the composer, Delete after a confirm | Done | `chat-07b-thread-menu`, `chat-07c-thread-edit` |
| Channel / DM details: Mute, Search in the conversation, Copy link as round buttons; topic; pinned messages | Done | `chat-06h-channel-info`, `chat-06i-channel-muted`, `chat-08b-dm-info` |
| Sheets fit short screens (360x360, keyboard up): they scroll instead of running off the top | Done | `dist/ui-360/chat-05-message-menu` |
| Reaction picker: frequently used, categories, custom emoji, search | Done | `chat-06-reaction-picker`, `chat-06a`, `chat-06b` |
| Picker emoji instant and offline (bundled pictures) | Done | `phone/qml/emoji`, `gen_emoji_pics.py` |
| Full-screen image viewer with pinch zoom | Done | `chat-11`, `chat-12` |
| Animated typing dots | **Differs** | Typing shows as text in the header; no animation in a list or header keeps the ARM11 idle |

## Elsewhere

| Item | Status | Where / screenshot |
|---|---|---|
| Search: field, Messages / People / Channels / Files, open at the message, "Jump to latest" | Done | `main-07-search` |
| Threads inbox | Done | `main-06-threads` |
| Status: small reconnecting / offline pill, never modal; "Can't reach the relay" with Retry / Change relay; session ended → sign-in | Done | `main-08-reconnecting`, `main-09-relay-unreachable` |
| Empty and failed views share one look: glyph, title, help line, the app's green and outlined buttons (not Belle's stock blue) | Done | `EmptyState.qml`; `main-09-relay-unreachable` |
| Sign-in: workspace, Email code · SSO · Token, code page, computer hand-off | Done | `login-01` to `login-06` |
| Direct mode sign-in on the phone: SSO in the phone's browser then paste the `ul-slack://` address; paste token and d cookie | Done | `login-07` to `login-09` |
| Error screens and the sign-out dialog name Slack, not the relay, in direct mode | Done | `HomePage.qml`, `ChatPage.qml`, `main.qml` |
| Setup: relay address and key, or Directly with a probe | Done | `setup-01`, `setup-02`, `direct-05-setup-direct` |
| Links, e-mail addresses and phone numbers open in the phone's apps | Done | `js/render.js`, `main.qml openLink` |
| Background alerts (tone, vibration, popup) per Alerts settings and DND | Done | `main.qml alert`; hardware unverified |
