"""Signing the relay in to Slack (slacklet core/auth InternalSlackAuthenticator.kt).

Three ways in, one state machine the phone drives through /login/*:

  email  : auth.findTeam(domain) -> auth.emailToken(user, email, team) -> Slack emails a
           magic link -> the link (or its token) comes back -> auth.loginMagic(team,
           magic_token[, two_factor_pin]) -> token + Set-Cookie d=.
  sso    : auth.findTeam -> auth.sso(team, redir="ul-slack://", v2=true) -> the user signs in
           at their identity provider in ANY browser; the browser ends on a ul-slack:// (or
           magic-login-sso) address it cannot open; that address is pasted on the relay's
           hand-off page /auth/<code> -> auth.loginMagicSSO(team, magic_token).
  token  : a web-client token (xoxc-) and the `d` cookie pasted on the hand-off page, or
           `slackrelay --set-token` on the server; checked with auth.test.

The session (token + d) never goes to the phone: the phone only ever sees the state below.
The hand-off page is reached with a short one-time code shown on the phone, so the
session can be typed on a computer rather than on the N8.

On a shared relay anyone can make such a page and send it to someone else. So there a
session given to the page is only held: the computer shows a number, and nothing is signed
in until that number is typed on the phone that started it.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable
from urllib.parse import parse_qs, urlparse

from .slack_http import Session, SlackError, SlackHttp, d_cookie

log = logging.getLogger("slackrelay.auth")

SSO_REDIRECT = "ul-slack://"
HANDOFF_TTL = 15 * 60
CONFIRM_TTL = 10 * 60
CONFIRM_TRIES = 3
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O/1/I: read off a phone screen
# An Enterprise Grid id ("e0123abcd"): findTeam can't say whether a workspace belongs to it.
ENTERPRISE_ID = re.compile(r"^e(?=[a-z]*[0-9])[a-z0-9]{4,}$")
TWO_FACTOR_ERRORS = {"two_factor_required", "missing_two_factor_pin", "two_factor_setup_required"}  # VERIFY-LIVE
FRIENDLY = {
    "team_not_found": "Slack doesn't know that workspace.",
    "invalid_email": "That email address doesn't look right.",
    "user_not_found": "No account with that email in this workspace.",
    "invalid_magic_token": "That sign-in link has expired or was used already. Ask for a new one.",
    "expired_magic_token": "That sign-in link has expired. Ask for a new one.",
    "invalid_two_factor_pin": "That two-factor code is wrong.",
    "ratelimited": "Slack asked to slow down. Wait a minute and try again.",
    "network": "Slack can't be reached from the relay.",
    "invalid_auth": "Slack didn't accept that token and cookie.",
    "not_authed": "Slack didn't accept that token and cookie.",
}


class AuthFailed(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(code)
        self.code, self.message = code, message or FRIENDLY.get(code, "Sign-in failed (%s)." % code)


# why: a parser/loop whose branches mirror the Slack protocol; splitting it hides the flow
def magic_token_from(raw: str) -> str | None:  # NOSONAR
    """InternalSlackAuthenticator.magicTokenFromRedirect: the path segment after
    `magic-login-sso`, else ?magic_token= / ?token=, else the same keys in the fragment.
    Also accepts the bare token and the emailed `z-app-…` link (VERIFY-LIVE)."""
    raw = (raw or "").strip()
    if not raw:
        return None
    if "://" not in raw and "/" not in raw and "?" not in raw:
        return raw if len(raw) >= 6 else None
    u = urlparse(raw)
    segs = [s for s in u.path.split("/") if s]
    if u.netloc == "magic-login-sso" and segs:   # ul-slack://magic-login-sso/<token>
        return segs[0]
    if "magic-login-sso" in segs:
        i = segs.index("magic-login-sso")
        if i + 1 < len(segs) and segs[i + 1]:
            return segs[i + 1]
    q = parse_qs(u.query)
    for k in ("magic_token", "token"):
        if q.get(k) and q[k][0]:
            return q[k][0]
    f = parse_qs(u.fragment)
    for k in ("magic_token", "token"):
        if f.get(k) and f[k][0]:
            return f[k][0]
    for s in reversed(segs):                    # https://<team>.slack.com/z-app-<team>-<n>-<hash>
        if s.startswith("z-app-") or s.startswith("z-"):
            return s
    return None


def looks_like_session(token: str, d: str) -> bool:
    token, d = token.strip(), d.strip()
    return token.startswith("xoxc-") and len(token) > 20 and len(d) > 20 and " " not in token + d


@dataclass
class Held:
    """A session given to the page, waiting for the phone to type `number`. Memory only."""
    creds: dict = field(repr=False)
    done: LoginState = field(repr=False)
    number: str = field(repr=False)
    until: float = 0.0
    tries: int = CONFIRM_TRIES


@dataclass
class LoginState:
    step: str = "idle"            # idle | team | email_sent | two_factor | sso | confirm | done | error
    domain: str = ""
    team_id: str = ""
    team_name: str = ""
    sso: bool = False
    sso_required: bool = False
    email: str = ""
    error: str = ""
    message: str = ""
    handoff: str = ""             # one-time code for /auth/<code>
    handoff_until: float = 0.0
    sso_url: str = ""
    magic: str = field(default="", repr=False)   # held only between loginMagic and the 2FA pin
    held: Held | None = field(default=None, repr=False)   # never in public(); gone with this state

    def public(self) -> dict:
        live = self.handoff and self.handoff_until > time.time()
        return {"step": self.step, "domain": self.domain, "team": self.team_name, "team_id": self.team_id,
                "sso": self.sso, "sso_required": self.sso_required, "email": self.email,
                "error": self.error, "message": self.message,
                "handoff": self.handoff if live else "", "handoff_expires": int(self.handoff_until) if live else 0}


Complete = Callable[[dict], Awaitable[None]]   # creds -> None (account stores them, starts the bridge)
Vet = Callable[[dict], Awaitable[dict]]        # creds -> creds, or AuthFailed if they'd be refused


def workspace_refused(allowed: list[str]) -> AuthFailed:
    return AuthFailed("workspace_not_allowed", "This relay is only for these Slack workspaces: %s." % ", ".join(allowed))


class SignIn:
    def __init__(self, base: str, on_session: Complete, allowed: list[str] | None = None, shared: bool = False,
                 vet: Vet | None = None):
        self.base = base
        self.allowed = allowed or []     # checked early here, and again on the session (account.py)
        self.shared = shared             # many users: anyone can make a sign-in page
        self.code_len = 8 if shared else 6
        self.on_session = on_session
        self.vet = vet
        self.state = LoginState()
        self._http: SlackHttp | None = None
        self._handoff_busy = False   # a POST to /auth/<code> is mid-sign-in

    def http(self) -> SlackHttp:
        if self._http is None:
            self._http = SlackHttp(self.base, Session())
        return self._http

    async def close(self) -> None:
        if self._http is not None:
            await self._http.close()
            self._http = None

    def reset(self) -> dict:
        self._drop_held()               # its expiry timer holds the old state, and the credentials in it
        self.state = LoginState()
        return self.state.public()

    def _fail(self, e: SlackError | AuthFailed) -> AuthFailed:
        code = e.code if isinstance(e, AuthFailed) else e.error
        err = e if isinstance(e, AuthFailed) else AuthFailed(code)
        self.state.error, self.state.message = err.code, err.message
        log.info("sign-in step failed: %s", err.code)
        return err

    # ---------------------------------------------------------------- workspace
    async def find_team(self, domain: str) -> dict:
        domain = domain.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        for suffix in (".enterprise.slack.com", ".slack.com"):
            if domain.endswith(suffix):
                domain = domain[: -len(suffix)]
        if not domain or len(domain) > 80:
            raise self._fail(AuthFailed("bad_domain", "Type your workspace's address, like acme for acme.slack.com."))
        try:
            data = await self.http().call("auth.findTeam", {"domain": domain}, auth=False)
        except SlackError as e:
            raise self._fail(e)
        if not data.get("team_id"):
            raise self._fail(AuthFailed("team_not_found"))
        # With an enterprise on the list, only the session can tell (Account._check_workspace).
        if (self.allowed and domain not in self.allowed and str(data["team_id"]).lower() not in self.allowed
                and not any(ENTERPRISE_ID.match(a) for a in self.allowed)):
            raise self._fail(workspace_refused(self.allowed))
        st = self.state = LoginState(step="team", domain=domain, team_id=data["team_id"],
                                     team_name=data.get("team_name") or domain, sso=bool(data.get("sso")))
        # sso_required is a string in slacklet's DTO ("true"/"false"/"admins"…): VERIFY-LIVE.
        st.sso_required = str(data.get("sso_required") or "").lower() in ("true", "1", "all", "required")
        return st.public()

    def _need_team(self) -> None:
        if not self.state.team_id:
            raise self._fail(AuthFailed("no_team", "Choose a workspace first."))

    # ---------------------------------------------------------------- email
    async def send_email(self, email: str) -> dict:
        self._need_team()
        email = email.strip()
        if "@" not in email or len(email) > 200:
            raise self._fail(AuthFailed("invalid_email"))
        try:
            await self.http().call("auth.emailToken",
                                   {"user": email, "email": email, "team": self.state.team_id}, auth=False)
        except SlackError as e:
            raise self._fail(e)
        self.state.step, self.state.email, self.state.error, self.state.message = "email_sent", email, "", ""
        return self.state.public()

    async def redeem(self, link: str, pin: str | None = None) -> dict:
        """The emailed link (or its token) -> auth.loginMagic. A 2FA account answers
        two_factor_required first; the pin comes in a second call."""
        self._need_team()
        token = magic_token_from(link) if link else self.state.magic
        if not token:
            raise self._fail(AuthFailed("bad_link", "Paste the whole sign-in link from Slack's email."))
        params = {"team": self.state.team_id, "magic_token": token}
        if pin:
            params.update(two_factor_pin=pin.strip().replace(" ", ""), two_factor_native_supported="false")
        try:
            data, cookies = await self.http().call_raw("auth.loginMagic", params, auth=False)
        except SlackError as e:
            if e.error in TWO_FACTOR_ERRORS:
                self.state.step, self.state.magic = "two_factor", token
                self.state.error, self.state.message = "", "Type the code from your authenticator app."
                return self.state.public()
            raise self._fail(e)
        if not data.get("token"):
            # slacklet: "Slack wants another step: <redir>" / reason
            raise self._fail(AuthFailed("another_step", "Slack wants another step this relay can't do (%s)."
                                        % (data.get("reason") or "redir")))
        await self._complete(data, d_cookie(cookies))
        return self.state.public()

    # ---------------------------------------------------------------- SSO
    async def sso_start(self) -> dict:
        await self.fresh_sso_url()
        self.new_handoff()
        return self.state.public()

    async def fresh_sso_url(self) -> str:
        """A new SSO address. A SAML request works once, so every attempt needs its own."""
        self._need_team()
        try:
            data = await self.http().call("auth.sso", {"team": self.state.team_id, "redir": SSO_REDIRECT,
                                                       "v2": "true"}, auth=False)
        except SlackError as e:
            raise self._fail(e)
        if not data.get("url"):
            raise self._fail(AuthFailed("no_sso_url", "Slack did not return an SSO address."))
        self.state.step, self.state.sso_url = "sso", data["url"]
        return data["url"]

    async def sso_finish(self, redirect: str) -> dict:
        self._need_team()
        token = magic_token_from(redirect)
        if not token:
            raise self._fail(AuthFailed("bad_link", "Paste the address the browser ended on (it starts with ul-slack://)."))
        try:
            data, cookies = await self.http().call_raw("auth.loginMagicSSO",
                                                       {"team": self.state.team_id, "magic_token": token}, auth=False)
        except SlackError as e:
            raise self._fail(e)
        await self._complete(data, d_cookie(cookies), from_page=True)
        return self.state.public()

    # ---------------------------------------------------------------- token paste
    async def use_session(self, token: str, d: str) -> dict:
        token, d = token.strip(), d.strip()
        if d.startswith("d="):
            d = d[2:]
        if not looks_like_session(token, d):
            raise self._fail(AuthFailed("bad_token", "That isn't an xoxc- token and d cookie."))
        probe = SlackHttp(self.base, Session(token, d))
        try:
            data = await probe.call("auth.test", {})
        except SlackError as e:
            raise self._fail(e)
        finally:
            await probe.close()
        creds = {"token": token, "d": d, "team_id": data.get("team_id") or "", "user_id": data.get("user_id") or "",
                 "domain": urlparse(data.get("url") or "").netloc.split(".")[0]}
        done = LoginState(step="done", team_id=data.get("team_id") or "", team_name=data.get("team") or "")
        await self._from_page(creds, done)
        return self.state.public()

    async def _hand_over(self, creds: dict) -> None:
        try:
            await self.on_session(creds)
        except AuthFailed as e:      # refused: wrong workspace, or the relay is full
            raise self._fail(e)

    async def _from_page(self, creds: dict, done: LoginState) -> None:
        """A session that arrived on the hand-off page rather than from the phone."""
        if not self.shared:
            await self._hand_over(creds)
            self.state = done
            return
        if self.vet is not None:        # refuse here, where the person can read why
            try:
                creds = await self.vet(creds)
            except AuthFailed as e:
                raise self._fail(e)
        number = "%06d" % secrets.randbelow(10 ** 6)
        self.state.held = Held(creds, done, number, time.time() + CONFIRM_TTL)
        self.state.step, self.state.error, self.state.message = "confirm", "", ""
        asyncio.get_running_loop().call_later(CONFIRM_TTL, self._expire_held, self.state, number)

    async def confirm(self, number: str) -> dict:
        """The phone's half: the number the computer showed."""
        held = self.state.held
        if held is None or held.until < time.time():
            self._drop_held()
            raise self._fail(AuthFailed("confirm_expired", "That sign-in has expired. Start it again."))
        if not secrets.compare_digest(number.replace(" ", "").encode(), held.number.encode()):
            held.tries -= 1
            if held.tries > 0:
                raise self._fail(AuthFailed("wrong_code", "That isn't the code the computer shows."))
            self._drop_held()
            raise self._fail(AuthFailed("confirm_failed", "Wrong code three times. Start the sign-in again."))
        self._drop_held()               # taken before any await: one use
        await self._hand_over(held.creds)
        self.state = held.done
        return self.state.public()

    @staticmethod
    def _expire_held(state: LoginState, number: str) -> None:
        """Forget an unconfirmed session at its deadline; a newer one has its own number and timer."""
        if state.held is not None and state.held.number == number:
            state.held = None
            if state.step == "confirm":
                state.step = "team"

    def _drop_held(self) -> None:
        self.state.held = None
        if self.state.step == "confirm":
            self.state.step = "team"

    async def _complete(self, data: dict, d: str | None, from_page: bool = False) -> None:
        token, user, team = data.get("token"), data.get("user"), data.get("team")
        if not token or not user or not team:
            raise self._fail(AuthFailed("incomplete", "Slack returned no session."))
        if not d:
            # Without the d cookie an xoxc- token is refused by the API: VERIFY-LIVE.
            raise self._fail(AuthFailed("no_cookie", "Slack returned no session cookie."))
        domain = self.state.domain
        self.state.magic = ""
        creds = {"token": token, "d": d, "team_id": team, "user_id": user, "domain": domain}
        done = LoginState(step="done", domain=domain, team_id=team, team_name=self.state.team_name)
        if from_page:
            await self._from_page(creds, done)
        else:
            await self._hand_over(creds)
            self.state = done

    # ---------------------------------------------------------------- hand-off page
    def new_handoff(self) -> str:
        self._drop_held()
        self.state.handoff = "".join(secrets.choice(CODE_ALPHABET) for _ in range(self.code_len))
        self.state.handoff_until = time.time() + HANDOFF_TTL
        return self.state.handoff

    def handoff_ok(self, code: str) -> bool:
        st = self.state
        return bool(st.handoff) and st.handoff_until > time.time() and secrets.compare_digest(
            code.strip().upper(), st.handoff)

    def claim_handoff(self, code: str) -> bool:
        """Take the code for one sign-in attempt. There is no await between the check and the
        claim, so of two concurrent POSTs with the same code only the first gets it; the other
        must not start a second sign-in that could replace the session the first one wrote."""
        if self._handoff_busy or not self.handoff_ok(code):
            return False
        self._handoff_busy = True
        return True

    def release_handoff(self) -> None:
        """Give the claim back after a failed attempt, so the same code can be tried again."""
        self._handoff_busy = False

    def end_handoff(self) -> None:
        """Consume the code after a successful sign-in."""
        self.state.handoff, self.state.handoff_until = "", 0.0
        self._handoff_busy = False


CODE_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<title>Symbslack sign-in</title>
<style>body{{font:16px system-ui,sans-serif;background:#1a1d21;color:#d1d2d3;max-width:24em;margin:3em auto;padding:0 1em;text-align:center}}
input{{width:100%;box-sizing:border-box;font:700 2em ui-monospace,monospace;letter-spacing:.15em;text-align:center;text-transform:uppercase;padding:.4em;margin:.5em 0;background:#232529;color:#fff;border:2px solid #565856}}
button{{font:inherit;width:100%;padding:.8em;background:#007a5a;color:#fff;border:0}}.err{{color:#e01e5a}}</style></head><body>
<h1>Symbslack sign-in</h1><p>Type the code your phone is showing.</p>
<p class="err">{error}</p>
<form method="get" action="{action}">
<input name="code" aria-label="Code from your phone" maxlength="20" autocomplete="off" autocapitalize="characters" spellcheck="false" autofocus required>
<button>Continue</button></form></body></html>"""

HANDOFF_PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Symbslack sign-in</title>
<style>body{{font:16px system-ui,sans-serif;background:#1a1d21;color:#d1d2d3;max-width:36em;margin:2em auto;padding:0 1em}}
input,textarea{{width:100%;box-sizing:border-box;font:inherit;padding:.5em;margin:.3em 0 1em;background:#232529;color:#fff;border:1px solid #323538}}
button{{font:inherit;padding:.6em 1.2em;background:#007a5a;color:#fff;border:0}}a{{color:#1d9bd1}}
pre{{background:#232529;padding:.6em;white-space:pre-wrap;word-break:break-all}}li{{margin:.5em 0}}
.warn{{border:2px solid #ecb22e;padding:.6em .8em}}.note{{color:#9a9c9e;font-size:.9em}}.err{{color:#e01e5a}}</style></head><body>
<h1>Sign the relay in to {team}</h1>
{warning}
<p class="err">{error}</p>
{sso}
<h2>Or: paste your browser's session</h2>
<ol>
<li>On this computer open <a href="https://app.slack.com/" target="_blank" rel="noopener noreferrer">app.slack.com</a>
and sign in to your workspace in the browser (not the Slack app).</li>
<li>Open the developer tools: F12 (Mac: Cmd+Option+I).</li>
<li><b>Token:</b> in the Console tab paste this and press Enter (if the browser refuses the paste, type
<code>allow pasting</code> first):<pre>Object.values(JSON.parse(localStorage.localConfig_v2).teams).map(t =&gt; t.name + &quot;: &quot; + t.token)</pre>
Copy the <code>xoxc-</code> value of your workspace.</li>
<li><b>d cookie:</b> Application tab (Firefox: Storage), Cookies, https://app.slack.com, the cookie named
<code>d</code>: copy its whole value (<code>xoxd-</code>...).</li>
<li>Paste both below. Don't sign out in that browser afterwards: it is the same session.</li></ol>
<p class="note">These two give full access to your account. Don't send them to anyone.</p>
<form method="post"><input type="hidden" name="kind" value="token">
<label>Token (starts with xoxc-)<input name="token" autocomplete="off" spellcheck="false"></label>
<label>d cookie (starts with xoxd-)<input name="d" autocomplete="off" spellcheck="false"></label>
<button>Use this session</button></form>
<p class="note">They're kept on the relay and never sent to the phone.
This page works once, for 15 minutes.</p></body></html>"""

# On a shared relay anyone can make one of these pages and send it to someone else.
SHARED_WARNING = """<p class="warn"><b>Only continue if your own phone is showing this sign-in code right now.</b>
Whoever's phone made it gets your Slack account. If someone sent you this link or code, close it.</p>"""

SSO_BLOCK = """<h2>Single sign-on</h2>
<ol><li><a href="{url}" target="_blank" rel="noopener noreferrer">Open your workspace's sign-in</a>. Each click is a
new link. In the new tab press F12 and open <b>Console</b> before you sign in.</li>
<li>Sign in. The last page tries to open an address starting with <code>ul-slack://</code>. Copy it: right-click its
"open Slack" link and copy the link address, or take it from the Console line that says it failed to launch.</li>
<li>Paste it here:</li></ol>
<form method="post"><input type="hidden" name="kind" value="sso">
<textarea name="redirect" rows="3" autocomplete="off" spellcheck="false"></textarea>
<button>Finish sign-in</button></form>"""

CONFIRM_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>One more step</title>
<style>body{{font:16px system-ui,sans-serif;background:#1a1d21;color:#d1d2d3;max-width:36em;margin:2em auto;padding:0 1em}}
.num{{font:700 4em ui-monospace,monospace;letter-spacing:.15em;text-align:center;background:#232529;border:2px solid #565856;padding:.3em 0;color:#fff}}.warn{{border:2px solid #ecb22e;padding:.6em .8em}}
</style></head><body><h1>One more step</h1><p>Type this code on your phone:</p><p class="num">{number}</p>
<p class="warn"><b>Only type it into your own phone. Never send it to anyone.</b> Someone who asks you for this code
is trying to get into your Slack account: close this page.</p></body></html>"""

DONE_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Signed in</title>
<style>body{font:16px system-ui,sans-serif;background:#1a1d21;color:#d1d2d3;max-width:36em;margin:2em auto}</style>
</head><body><h1>Signed in</h1><p>Go back to the phone; it picks this up by itself.</p></body></html>"""
