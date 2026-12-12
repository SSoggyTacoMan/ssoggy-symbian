# /goal prompts

One prompt per app. Paste the whole block after `/goal `. Each is self-contained: it names the plan file, the rules that matter most, how to
work through the milestones, what "done" means, and what the agent must not do. Run one app per session, in a fresh session, from the monorepo root.

Before the first run: `cd ~/symbian-monorepo`, make sure the three plan files are on the branch you want to build on (they are untracked right now),
and let the agent create its own `quality/<app>` branch.

---

## WhatsApp (Symchat), suggested first

```
Execute the quality plan in /Users/maaren/symbian-monorepo/docs/quality-plans/WHATSAPP-QUALITY-PLAN.md for the app in /Users/maaren/symbian-monorepo/apps/whatsapp, milestones W0 to W8, in order.

Start by reading, completely: that plan, /Users/maaren/symbian-monorepo/docs/quality-plans/00-INDEX-AND-SHARED.md (shared rules, licence matrix, workstreams X1-X9), apps/whatsapp/CLAUDE.md, README.md, docs/PLAN.md and gateway/README.md. Then read the files section 13 of the plan lists. Do not code before you have done this.

Hard rules (the plan has the full list in section 1):
- Create branch quality/whatsapp from a clean main (check git status first; the checkout may be on another branch; the untracked docs/quality-plans/ folder must come with you). Commit small and often on that branch: "Area: what changed", tests and docs in the same commit, ending with the line "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>".
- NEVER push, open a PR, merge, run a paid CI build, deploy, or touch gateway/deploy.sh or any server config. Merging to main deploys the relay and publishes a .sis.
- Symchat is MIT. Copy code only from MIT/BSD/ISC/Apache/MPL sources. GPL, AGPL and unlicensed repos (WhatsBelle, wazapp, nokia-whatsapp, mautrix, whatsappgo...) are read for ideas only.
- No bulk, broadcast, auto-reply, scheduled-send or scraping features. Every new send-like feature shares the existing send budget and needs a test proving it.
- Never write secrets, relay keys, webhook secrets or phone numbers to git, logs or output. Add redaction tests.
- Never claim "verified on N8" or "verified with a real account": only the owner can. Use exactly these words in docs and your report: tested against the fake gateway / rendered (UI harness) / compile-checked / not verified on N8. Anything you cannot check, write "not verified" instead of guessing.
- If something is not decidable from the plan, pick the plan's default, leave a small decision point and list it in the final report. Do not stop to ask.

How to work: finish a milestone completely (code, tests, docs, harness scenario where it applies, commit) before starting the next. After each milestone run the checks in section 8 of the plan (relay pytest with ffmpeg, uiharness, test_util_js, tools/qml4check/run.sh, isolation suite) and fix failures before moving on. Keep a running log in apps/whatsapp/docs/JOURNAL.md (create it) with dated entries. Do protocol changes as optional fields and document them in docs/PROTOCOL.md. Split monoliths only after characterization tests exist. Milestones or checklist items that need the owner (real WhatsApp account, N8) must be written up as ready-to-run rows in docs/VERIFY-LIVE.md and docs/HARDWARE.md, then you continue with everything that does not depend on them.

Done when ALL are true: milestones W0-W8 are implemented with tests, or any unfinished part is listed in the README status table with exactly what remains; relay pytest, isolation suite, uiharness, test_util_js and qml4check all pass on the final commit; docs/PROTOCOL.md, VERIFY-LIVE.md, HARDWARE.md and PERFORMANCE.md exist; no secrets in git history of the branch; nothing pushed. Then write the final report (milestones done, test counts before and after, screenshot list, what is only tested against the fake gateway, what needs the owner, licence notes for every reference that influenced code, decisions made) and stop.
```

---

## Discord (Symbiscord)

```
Execute the quality plan in /Users/maaren/symbian-monorepo/docs/quality-plans/DISCORD-QUALITY-PLAN.md for the app in /Users/maaren/symbian-monorepo/apps/discord, milestones D0 to D9, in order.

Start by reading, completely: that plan, /Users/maaren/symbian-monorepo/docs/quality-plans/00-INDEX-AND-SHARED.md, apps/discord/CLAUDE.md, README.md, docs/PROTOCOL.md, docs/DIRECT-MODE.md, docs/ROADMAP.md, docs/JOURNAL.md and phone/README.md, then the files section 14 of the plan lists. Do not code before you have done this.

Hard rules (full list in section 1 of the plan):
- Create branch quality/discord from a clean main (check git status first; bring the untracked docs/quality-plans/ folder with you). Commit small and often: "Area: what changed" (Relay:, Phone:, Direct mode:, Docs:, CI:), tests and docs in the same commit, ending with "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>".
- NEVER push, open a PR, merge, run a paid CI build, deploy, or touch relay/deploy/ or the server. Merging to main auto-deploys the shared production relay and publishes a .sis.
- PROTOCOL PARITY is law: any change to relay/symrelay/render.py or api.py needs the same change in phone/qml/js/direct.js, a parity test in phone/tests/direct.test.js and a line in docs/PROTOCOL.md.
- Symbiscord is MIT. Copy only from MIT/BSD/ISC/Apache sources. GPL/AGPL/source-available repos (TriCord, discordo, endcord, kaicord...) are read for ideas only; never copy anything from endcord. Never edit phone/3rdparty/.
- ES3-style JS in QML (no let/const/=>), QtQuick 1.1, IDs and timestamps as strings, Text.PlainText for remote strings, no animation or clip in message delegates.
- Never write the Discord token, RELAY_KEY, relay/.env or QR secrets to git, logs or output. Test redaction.
- No automation features. Every new call type (search, profiles, threads, DM start) gets a rate limit and a line in the README ban-risk section. Friend requests are NOT built unless the plan says the owner agreed.
- Discord endpoint names in the plan's section 6 are from memory: verify each against discord-userdoccers (github.com/discord-userdoccers/discord-userdoccers) before coding it and record the check in docs/VERIFY-LIVE.md.
- Never claim "verified on N8". Use exactly: compile-checked / rendered (UI harness) / not verified on N8. Anything you cannot check: write "not verified".
- If something is undecidable from the plan, use the plan's default, leave a small decision point, list it in the final report. Do not stop to ask.

How to work: finish each milestone fully (code, tests, docs, harness scenario, commit) before the next; do D1 (UI harness) before any new UI. After each milestone run section 9 of the plan (relay pytest, node --test phone/tests/, native C tests, tools/qml4check/run.sh; the UI harness from D1 onward, once D1 creates it) and fix failures first. Split direct.js, Client.qml and ChatPage.qml only after characterization tests exist and keep exported names stable. Keep dated entries in docs/JOURNAL.md and move items in docs/ROADMAP.md. Anything that needs the owner (N8, real Discord) becomes ready-to-run rows in docs/HARDWARE.md and docs/VERIFY-LIVE.md; then continue with everything that does not depend on it. For D8 (Opus) only write the benchmark spike and its report; if the plan's "needs N8" condition applies, say "not measured" instead of inventing numbers.

Done when ALL are true: D0-D9 implemented with tests, or any unfinished part listed in the README status table with exactly what remains; relay pytest, node tests, native C tests, harness and qml4check pass on the final commit; docs/HARDWARE.md, PERFORMANCE.md and the updated PROTOCOL.md and DIRECT-MODE.md exist; README status table distinguishes compile-checked / rendered / not verified on N8; no secrets in the branch history; nothing pushed. Then write the final report (milestones, test counts before and after, screenshots, unverified areas, licence notes for each influencing reference, decisions made) and stop.
```

---

## Spotify (Symspot)

```
Execute the quality plan in /Users/maaren/symbian-monorepo/docs/quality-plans/SPOTIFY-QUALITY-PLAN.md for the app in /Users/maaren/symbian-monorepo/apps/spotify, milestones S0 to S9, in order.

Start by reading, completely: that plan, /Users/maaren/symbian-monorepo/docs/quality-plans/00-INDEX-AND-SHARED.md, apps/spotify/CLAUDE.md, README.md, PLAN.md, HANDOFF_PLAN.md (especially section 6, the traps), BITCHORD_PLAN.md, NOTICE.md, phone/TESTING.md and phone/TESTING_BACK.md, then the files section 13 of the plan lists. Do not code before you have done this.

Hard rules (full list in section 1 of the plan):
- Create branch quality/spotify from a clean main (check git status first; bring the untracked docs/quality-plans/ folder with you). Commit small: "Area: what changed", tests and docs together, ending with "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>".
- NEVER push, open a PR, merge, run a paid CI build or deploy. Merging to main publishes a .sis through Symstore.
- Symspot is GPL-3.0-only: you may adapt MIT/BSD/ISC/Apache and GPL-3.0 code (Jukeberry, go-librespot, spotify-qt...) with credit in NOTICE.md and the file header. NOT GPL-2.0-only (mobbler), unlicensed or source-available code. Update NOTICE.md for every port.
- Keep BITCHORD_PLAN.md markers honest: [x] done and tested, [~] built but not tried on the N8, [ ] not started. NEVER turn a [~] into [x]; only the owner can after a hardware run.
- Do NOT start the motion work (D2 page slide, D4 conveyor, E2 word-by-word Flow) or any new heavy animation before the owner has recorded frame numbers from the N8. Ship the Lite mode switch (default on) and the frame meter first, as the plan says.
- Never add offline downloading or any bypass of what librespot plays live. Unofficial lyric mirrors stay off by default behind a config switch.
- All Spotify specifics stay in one relay module (webapi.py/auth.py/commands.py). The phone never sees a Spotify token. Never write client secrets, tokens, pairing keys or librespot credentials to git, logs or output. Test redaction.
- ES5 JS in QML (.pragma library in js/), QtQuick 1.1, no let/const/=>, no QML id equal to a child's property name. Do not hand-edit icons; use phone/tools/make_icons.py. Never commit the signing key. Ruff must stay clean.
- librespot flags and go-librespot features named in the plan are from memory: verify against the installed --help or the repo before relying on them. If you cannot verify, say "not verified".
- Never claim "verified on N8". Use exactly: compile-checked / rendered (UI harness) / not verified on N8.
- If something is undecidable from the plan, use its default, leave a small decision point, list it in the final report. Do not stop to ask.

How to work: finish each milestone fully (code, tests, docs, commit) before the next. S2 is the owner's N8 gate: prepare the extended test sheet and results template in docs/HARDWARE.md, then CONTINUE with milestones that do not depend on the results (S3, S4, S5, and non-motion parts of S6-S9); do not wait idle and do not mark any hardware row as passed. After each milestone run section 8 of the plan (relay pytest with the dev extra, uvx ruff check, qmlcheck.py, the Node tests, tools/qml4check/run.sh; the UI harness from S1 onward, once S1 creates it; C++ shell tests only if Qt is available, otherwise say "not run" and why). Create docs/PROTOCOL.md, docs/HARDWARE.md and docs/PERFORMANCE.md as the plan says. For the go-librespot spike (S6b) only write the comparison report; do not switch backends.

Done when ALL are true: S0-S9 implemented with tests, or any unfinished part (including anything blocked on the owner's N8 results) listed in the README status table with exactly what remains; relay tests, ruff, qmlcheck, Node tests, harness and qml4check pass on the final commit; docs/PROTOCOL.md, HARDWARE.md, PERFORMANCE.md exist; NOTICE.md lists every port; BITCHORD_PLAN markers unchanged except honest new [~]/[ ] entries; no secrets in the branch history; nothing pushed. Then write the final report (milestones, test counts before and after, screenshots, what is still [~], what needs the N8, licence notes, decisions made) and stop.
```

---

## Slack (later, after your first hardware test)

Not written yet on purpose: Slack has never run on a phone, so the best `/goal` is built from your real bug list. After the first N8 test, paste your findings and ask for a Slack plan in the same shape as these.
