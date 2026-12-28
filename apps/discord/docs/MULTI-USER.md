# One relay, several people

Off by default: a relay serves one Discord account (README → *Run your own relay*). With
`RELAY_USERS` set to 2 or more, several people can sign in, each into their own account, and a
stolen database, backup or disk gives an attacker **no Discord token** (backups from before you
turned it on may still hold the single user's plain one). Cached pictures stay
readable, so they're kept short-lived. Self-hosting stays the recommendation: nothing here can
protect you from the person who runs the server. Set-up: [relay/README.md](../relay/README.md#several-people-on-one-relay-optional).
Tested off-device with a fake Discord only: not yet tried with real accounts or on an N8.

## What can and can't be protected

| Threat | Protected? | How |
|---|---|---|
| Another user of the same relay | Yes | Every request is tied to one user's session. Separate Discord connection, database, event log, unread state, rate limit and media cache per user |
| Someone who steals the disk, a backup or `relay.db`: tokens | Yes | Tokens on disk are encrypted with a key that only the phone holds (below) |
| The same thief: cached messages and pictures | Partly | Not encrypted (SQLite and the image cache would need a key on every read). Kept small: the last messages per channel, and media cache files deleted after 24 h |
| Someone who learns a phone's session secret | Partly | They get that one account until it signs out. The secret never leaves the phone and the TLS channel, and sign-out from any device kills it |
| Strangers with the public `.sis` | Yes | Signing in needs an invite code from the relay's owner. Invites are single-use and expire |
| The relay's operator, or an attacker who controls the running process | **No** | The relay must hold the working token in memory to talk to Discord. Only self-hosting fixes this |

## Design

1. **Invite to sign in.** The owner runs `symrelay --invite`, which prints a single-use code that
   expires after 24 h. The phone sends it with the QR or token sign-in. There's a cap on users per
   relay (default 5: each account is a gateway connection, about 50–150 MB).
2. **Session secret per phone.** At sign-in the relay creates 32 random bytes and sends them to the
   phone once. The phone stores them, and the relay stores only their SHA-256 hash. The phone sends
   the secret with every request, replacing today's shared `RELAY_KEY`.
3. **Token encrypted with the phone's secret.** The Discord token is stored encrypted (AES-GCM) with
   a key derived from the session secret (HKDF). The relay can decrypt it only while a phone presents
   the secret. After a relay restart, accounts stay offline until their phone reconnects, which the
   app does on its own. So a stolen disk holds only ciphertext and hashes.
4. **Token only in memory while in use.** It's decrypted when the user's connection starts and kept
   only inside that connection. It never goes in logs, errors, events or any response. The one
   time it crosses the phone protocol is token sign-in (`POST /login/token`), as today: the phone
   sends it once over the pinned TLS connection, and the relay encrypts it at once. QR sign-in never
   sends it from the phone at all.
5. **Separate everything per user.** One `Bridge` per user, and a folder per user (`users/<id>/`)
   with its own `relay.db`, media cache and voice files, mode 0700. No route reads another user's
   folder, and tests check that.
6. **Forget idle accounts.** No phone for 30 days (configurable): the relay deletes that user's
   folder. It can't revoke the token at Discord then, because only the phone's secret can decrypt
   it, so the token stays valid until you sign out elsewhere or change your Discord password. The
   app says so. **Sign-out** from any phone ends the whole account, not just that phone: it revokes
   the token at Discord, ends every session of that user and deletes the folder. That is what
   makes a leaked session secret stoppable (table above).
7. **Limits per user**, not per relay: sends, uploads, forwards, long-polls and failed secrets (with
   a backoff per IP and per account).
8. **Audit log for the owner** with sign-in, sign-out, invite used and account forgotten: user id
   and time only, never content or tokens.

## Where the build differs from the plan above

- **Sign-in takes two calls.** `POST /login/session {invite}` hands out the session first, because
  the QR sign-in takes minutes and the phone must be someone while it waits.
- **The session goes in `X-Relay-Key`**, not a new header, so uploads, certificate pinning and log
  redaction work unchanged.
- **The media key is stable** (derived from the session secret) instead of new at every bootstrap:
  a new one would make the N8 download every picture again after each reconnect.
- **Messages are cached in memory only**, not in a database per user, so a stolen disk holds none.
- **No backoff for wrong session secrets:** they are 256 random bits. Wrong invite codes are limited.
- Decisions taken: single-user stays the default, idle accounts go after 30 days
  (`RELAY_IDLE_DAYS`), invites are single-use and expire after 24 h.
