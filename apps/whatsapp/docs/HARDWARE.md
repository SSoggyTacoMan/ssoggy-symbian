# Hardware test protocol (owner only)

Symchat has **never run on a Nokia N8**. Everything in the README is *compile-checked* (CI `.sis`, `tools/qml4check`),
*rendered* (desktop harness `tools/uiharness`) or *tested against the fake gateway*. This table turns "verified on an N8"
into a checkbox the owner ticks. **Agents never fill in a result.**

How to run: install the `.sis` from a branch build (the `Symchat-sis` artifact of `whatsapp-build-sis.yml`) or from `/dl` on your
relay. Note the firmware (`*#0000#`) and Qt version (Device Check page, row "Qt") at the top of each session.

| Firmware | Qt | Date | Tester |
|---|---|---|---|
| | | | |

Result values: `pass`, `fail (note)`, `untested`. Every row starts as `untested`.

## Install and first run

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H1 | Install | Open `http://<relay>:8080/dl`, tap *Install Symchat* | Installs; icon in the menu | untested | | |
| H2 | Cold start | Launch from the menu, time it | Welcome or chat list in < 4 s, no white screen | untested | | |
| H3 | Device Check | Settings → Device Check | Every row shows pass or a clear reason; "Copy report" copies text without the key | untested | | |
| H4 | TLS | Device Check row "TLS to the relay" against an `https://` relay | Pass on Reborn / Delight with the TLS patch; a clear "plain HTTP only" on stock Belle | untested | | |
| H5 | Trust dialog | First connection to an `https://` relay | Dialog shows host and SHA-256 fingerprint; Accept pins it | untested | | |
| H6 | Forget certificate | Settings → Certificate → Forget, reconnect | The trust dialog appears again | untested | | |
| H7 | Certificate changed | Swap the relay certificate | "The server's certificate changed" message; no request with the key goes out | untested | | |
| H8 | Signed HTTP fallback | Plain `http://` relay with signing on | Messages load; `X-Api-Key` absent from a packet capture | untested | | |
| H9 | Pairing code | Settings → Pair this phone → relay `admin approve CODE` | Phone gets its key without typing it | untested | | |

## Linking

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H10 | QR link | Fresh install, scan the QR with WhatsApp on the main phone | Chat list appears by itself | untested | | |
| H11 | Code link | Link → Phone number, type the 8-character code on the main phone | Chat list appears by itself | untested | | |

## Chats and messages

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H12 | Big chat list | Account with 100+ chats, scroll top to bottom | Smooth scroll, avatars fill in, no stall > 0.5 s | untested | | |
| H13 | Long chat | Open a chat with 100+ messages, scroll up to load older | Older pages load, scroll position kept | untested | | |
| H14 | Send and ticks | Send text, watch the ticks | Clock → ✓ → ✓✓ → blue | untested | | |
| H15 | Image viewer | Tap a photo, pinch | Full screen, zoom works | untested | | |
| H16 | New media rows | Receive a video, a PDF, a location, a contact, a link | Each shows its own row; links open in the browser | untested | | |
| H17 | Video hand-off | Tap a received video | Percentage on the play button, then saved to `E:\Videos\Symchat` and opens in the system player with sound (360p H.264 Baseline; black-screen risk on N8/E7/X7/C7) | untested | | |
| H18 | File download | Tap a received PDF | Saved to `E:\Downloads\Symchat`, size matches, opens in the PDF reader; tap again opens it without downloading | untested | | |
| H19 | Save photo | Long-press a photo → Save | Appears in `E:\Images` / Gallery | untested | | |
| H20 | Group info | Open a group → Options → Group info | Name, description, members; no Add/Remove | untested | | |
| H21 | Starred | Star a message, Options → Starred | It is listed and opens at the message | untested | | |
| H22 | Split-screen keyboard | Type a long message in portrait | Conversation stays visible above the keyboard | untested | | |
| H23 | Call key | Press the green key in a one-to-one chat | Phone's own "Call?" flow | untested | | |

## Voice

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H24 | Record 10 s | Hold the mic 10 s, release | Note sent; timer counted; plays on the main phone | untested | | |
| H25 | Slide to cancel | Hold, slide left | Nothing sent | untested | | |
| H26 | Lock | Hold, slide up | Recording continues without holding; Send button sends | untested | | |
| H27 | Preview | With "Preview before sending" on, record and play back | Plays before Send | untested | | |
| H28 | Voice in a row | Play the first of three received notes | All three play one after another | untested | | |
| H51 | Five-minute cap | Record past 5:00 | Stops at 5:00 with "Voice notes stop at 5 minutes"; the note goes to the preview (or is sent), not lost | untested | | |
| H52 | Save a photo | Long-press a received photo → Save to phone | "Saved in E:\Images\Symchat"; the Gallery shows it; no location in its details | untested | | |

## Background and network

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H29 | Notification, screen off | Minimise, lock, receive a message | Popup, tone and vibration per the profile | untested | | |
| H30 | Quick reply | Tap the popup → Reply | Quick-reply view; sent reply shows in the chat | untested | | |
| H31 | Quiet hours | Set quiet hours to cover now, receive a message | No sound, no vibration; message still arrives | untested | | |
| H53 | Reminders | Settings → Remind me every 2 minutes; minimise; receive a message; wait 7 minutes | Up to 3 extra popups, then none; opening the app stops them | untested | | |
| H54 | Chat after quick reply | Quick-reply to a chat from the popup, then Open that chat | The chat opens at the bottom with the reply; the list does not jump or freeze (Qt 6 harness froze here) | untested | | |
| H32 | Battery | One hour in the background, long-poll on | Note battery % used | untested | | |
| H33 | Relay restart | Restart the relay while a chat is open | "Reconnecting…", then back without losing messages | untested | | |
| H34 | Wi-Fi drop | Turn WLAN off 2 min, then on | Outbox sends what was queued, in order | untested | | |

## Appearance

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H35 | Font size | Settings → Text size Large | Bubbles and list text grow; nothing overlaps | untested | | |
| H36 | Theme | Switch the Belle theme dark ↔ light | Text stays readable on both | untested | | |

## Security and setup (W3)

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H37 | Trust dialog | Settings → Certificate → Forget, then open a chat on an https server | "Trust this server?" with the SHA-256 fingerprint in 4 lines; compare with `openssl x509 -fingerprint -sha256` on the server; Trust → chats load | untested | | |
| H38 | Changed certificate | Make a new certificate on the server, reload nginx, open the app | "Server certificate changed"; nothing loads until Forget | untested | | |
| H39 | Pin upgrade | Install over a build that pinned SHA-1 | Connects without asking; Settings shows "SHA-256 …" | untested | | |
| H40 | Signed requests | Home server on http `:8080` with `RELAY_HTTP_AUTH=signed` | Chats, send, photo, voice all work; Settings shows "Plain connection, requests signed" | untested | | |
| H41 | Clock off | Set the phone's clock 1 hour wrong, restart the app on the H40 server | Still works (the offset from `/health` is used) | untested | | |
| H42 | Pairing | Fresh install, Welcome → "No code? Pair this phone instead"; on the server `admin approve CODE` | Phone goes on to the QR code within ~5 s | untested | | |
| H43 | Device check | Settings → Device check → Copy report, paste into Notes | Every row filled; TLS "available"; free space matches File manager; no key or number in the text | untested | | |
| H44 | Device check tests | Tap Test vibration, Test notification | Phone vibrates; a discreet popup shows | untested | | |
| H45 | SNI | Put the relay behind an nginx with two `server_name`s on 9445, each with its own certificate; connect | Note which certificate the phone gets (the trust dialog shows its fingerprint): the right one means Qt 4.7 on Belle sends SNI | untested | | |
| H46 | Long chat | Open the busiest chat, scroll up through 5 pages of older messages | No stutter worse than the chat list; app memory (Application manager) noted before/after in JOURNAL | untested | | |
| H47 | No memory card | Remove the card, tap a document | Saved to `C:\Data\Downloads\Symchat` instead; a full drive says "Phone storage full?" | untested | | |
| H48 | Link preview | Receive a message with a news link | Card with picture and title appears within a few seconds; scrolling stays smooth with 10 cards on screen | untested | | |
| H49 | Mention | Someone @-mentions you in a group | Green edge on their bubble, "@you" in the text | untested | | |
| H50 | Poll and view once | Receive a poll and a view-once photo | Poll shows its options and "Vote on your main phone"; view once shows the label, no picture | untested | | |
