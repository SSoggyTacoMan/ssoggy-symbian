# What needs a check against real Slack

Slack's web-client API is undocumented. Every call shape in the relay comes from slacklet's
source and is pinned by the fake Slack in `relay/tests/fake_slack.py`. What slacklet doesn't do
was guessed from the browser client; those spots carry a `VERIFY-LIVE` comment in the code
(`grep -rn VERIFY-LIVE relay/slackrelay`) and are listed here. Mark each one when tried.

Status: **untested** = nobody has tried it against a real workspace yet. Everything below is untested today.

## Guesses (not in slacklet)

| What | Where | Status | If it's wrong |
|---|---|---|---|
| WebSocket URL `wss://wss-primary.slack.com/` and its query parameters | `config.py`, `slack_bridge.py` | untested | The relay falls back to polling after 3 failures (`SLACK_LIVE=auto`); everything still works, a few seconds slower |
| Gateway event names follow the old RTM ones (`message`, `reaction_added`, `*_marked`, …) | `slack_bridge.py` (gateway handler) | untested | Live updates arrive by polling only |
| Channel section event names (`channel_sections_*`) | `slack_bridge.py` | untested | Sections refresh on the next bootstrap instead of live |
| Sending typing over the WebSocket | `slack_bridge.py` `typing` | untested | Others don't see you type; nothing breaks |
| `users.setPresence` with a web token | `slack_bridge.py` | untested | Active / Away on the You tab has no effect |
| `pins.list` with a web token | `slack_bridge.py` | untested | Channel info shows no pins |
| `conversations.close` to hide a DM | `slack_bridge.py` | untested | "Hide" in the DM menu fails with a message |
| `users.prefs.set muted_channels` for Mute | `slack_bridge.py` | untested | Mute/Unmute fails with a message |
| Uploaded file's message `ts` from `files[0].shares` | `slack_bridge.py` `send_photo` | untested | The photo posts, but the phone shows it after the next refresh |
| `client.dms` preview shape; `channel_ids_page.channel_ids` in `client.channels` | `slack_bridge.py` | untested | DM previews or some channels missing |
| Browser `User-Agent` | `slack_http.py` | untested | Requests refused; change the string |
| Two-factor error names; `sso_required` values | `slack_auth.py` | untested | 2FA or SSO detection fails; the Token sign-in still works |
| The emailed `z-app-…` sign-in link format | `slack_auth.py` | untested | Type the code instead of pasting the link |
| An `xoxc-` token is refused without its `d` cookie | `slack_auth.py` | untested | Token sign-in asks for a cookie it may not need |
| Search scoped with `in:#channel` / `in:@name` (display name) from channel details | `ChannelInfoPage.qml` `act` | untested | A DM's Search finds nothing; type the person's handle instead |

## The manual run (owner, with your own workspace)

1. Sign in with Email code (and 2FA if you have it). Try SSO if your workspace uses it.
2. Compare Home sections, unread dots and mention badges with the official app.
3. Send, edit, delete, react, reply in a thread, upload a photo.
4. Read something in another Slack client: the N8's unread should clear within 10 s.
5. Leave the relay running an hour: does the WebSocket stay up (relay log), or did it fall back to polling?
6. Pause notifications for 30 min on the You tab: does Slack show you as snoozed?
7. Sign out from the phone: the relay's token file should be gone.

Record results in the Status column above (pass / fail / untested, with the date).
