# Live check against a real WhatsApp account (owner only)

Everything the relay knows about OpenWA comes from its docs and from the fake gateway (`relay/tests/fake_openwa.py`).
This list is what the **owner** runs, with a **spare number**, to turn "tested against the fake gateway" into
"verified with a real account". Agents never fill in a result. Read the ban-risk warning in the README first: keep the session
short, message only your own second phone, and never run anything in a loop.

Fill in once per session:

| Date | OpenWA version (`OPENWA_TAG`) | Engine (`ENGINE_TYPE`) | Relay version (`/health`) | Phone app version | Tester |
|---|---|---|---|---|---|
| | | | | | |

Result values: `pass`, `fail (note)`, `untested`. Every row starts as `untested`.

## 0. Record while you test

So the next agent can turn real payloads into fixtures instead of guesses:

```bash
cd gateway
docker compose -f docker-compose.yml -f docker-compose.record.yml up -d relay   # recording on (redacted)
# ... run steps L1-L34 ...
docker compose cp relay:/data/record ./record
docker compose up -d relay                                                      # recording off
python ../tools/record_openwa.py check ./record                                 # must say "0 problem(s)"
python ../tools/record_openwa.py fixtures ./record ../relay/tests/recorded --version <OPENWA_TAG>
```

The recorder (`relay/belle_relay/record.py`) swaps every phone number for a stand-in, replaces names and message text, and drops keys,
secrets, QR data and media bytes. `check` lists file and line of anything that still looks like a number or secret, never the value.
Delete `./record` once the fixtures are written. Fields still marked `# VERIFY-LIVE` in the relay are the ones a recording should cover.

## 1. Checklist

| # | Step | Expected | Result | Note |
|---|---|---|---|---|
| L1 | Link by QR (fresh install, scan with the main phone) | Phone moves to the chat list by itself | untested | |
| L2 | Unlink (Settings → Re-link), link by phone-number code | 8-character code; chat list appears | untested | |
| L3 | Chat list | Real chats, names, unread counts, group avatars | untested | |
| L4 | History of 3 chats (one group) | Last ~50 messages, right order, right sender names in the group | untested | |
| L5 | Receive text | Arrives within 2 s, notification when in background | untested | |
| L6 | Send text | Reaches the second phone; ticks ✓ → ✓✓ → blue | untested | |
| L7 | Send photo with caption | Arrives upright, without location data | untested | |
| L8 | Receive photo | Thumbnail, then full view | untested | |
| L9 | Send voice note (10 s) | Plays on the second phone as a voice note | untested | |
| L10 | Receive voice note | Plays on the N8 | untested | |
| L11 | Receive sticker | Shows | untested | |
| L12 | Reply (quote) both ways | Quote shows on both sides | untested | |
| L13 | React, change, remove reaction | Second phone shows each change; their reaction shows here | untested | |
| L14 | Edit own text within 15 min | Second phone shows "edited" | untested | |
| L15 | Delete for everyone | Second phone shows "This message was deleted" | untested | |
| L16 | Forward to another existing chat | Arrives marked as forwarded | untested | |
| L17 | Typing and recording indicators, both ways | Shown within a few seconds | untested | |
| L18 | Receive video, document, location, contact, link | Each shows its row (W5) | untested | |
| L19 | Group info of a group | Name, description, members (W6) | untested | |
| L20 | Stop the relay 1 min mid-chat, start it again | Phone reconnects; nothing lost | untested | |
| L21 | Restart OpenWA (`docker compose restart openwa`) | Session comes back without a new link | untested | |
| L22 | Log the linked device out from the main phone | Phone shows "Account unlinked"; relay `admin status` shows it | untested | |
| L23 | Link again after L22 | Works; old chats not mixed with new | untested | |
| L24 | `python -m belle_relay.admin status` during the session | Gateway version and engine (not \"unknown\": settles the `/health` shape), last webhook time, sends today all filled in | untested | |
| L25 | `admin sends off`, send a message from the phone, wait 1 min, `admin sends on` | Phone shows "Sending paused by the server"; nothing reaches WhatsApp while off; the message goes out within 5 min after on | untested | |
| L26 | After L22: `admin watch` | The user shows 1 logout in 7 days and the "ended the session" warning (settles which `session.status` OpenWA sends on a logout) | untested | |
| L27 | `admin backup /data/backup/t.db --slim`, copy it out, open with `sqlite3 t.db 'select name from users'` | Lists the users; no message rows; file mode `-rw-------` | untested | |
| L28 | Send a video, a GIF (from the GIF picker), a PDF, a location, a contact and a poll from the main phone to the linked account; `RELAY_RECORD_DIR` on | Each arrives with its `kind` on the phone; the recording settles the field names (`media.sizeBytes`, `media.filename`, `location.*`, `poll.*`, `isGif`/`gifPlayback`) | untested | |
| L29 | Send a view-once photo | Shows "View once message: open it on your phone"; nothing in the media folder (`find /data/media -newer …`). If OpenWA unwraps it into a plain image, note that here: then it shows as a photo | untested | |
| L30 | In a group, @-mention the linked account | `mentionedIds` arrives; the phone shows the green edge and "@you" | untested | |
| L31 | Turn on disappearing messages in a chat, send a text | `ephemeralDuration` arrives; the timer mark shows | untested | |
| L32 | Revoke ("delete for everyone") a received PDF after opening it on the phone | Relay removes its cached files; the card turns into "This message was deleted" | untested | |
| L33 | Open a group's info page (Options → Group info) for a group with a description and 2 admins | Name, description, member count, admins first with Owner/Admin badges; the recording settles `participants[].isAdmin/isSuperAdmin`, `description`, `createdAt` (W6) | untested | |
| L34 | Star a message on the phone, then look on the main phone | Starred list on the N8 shows it; the main phone does **not** (stars are relay-local by design); nothing sent (`admin status` sends unchanged) | untested | |

## 2. After the session

- Note anything that behaved differently from the expected column in `docs/JOURNAL.md`, with the OpenWA version.
- If OpenWA was updated for this session, follow the pin procedure in `gateway/README.md` ("Updating OpenWA").
