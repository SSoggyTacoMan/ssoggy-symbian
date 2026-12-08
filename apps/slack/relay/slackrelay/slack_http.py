"""The relay's only door to slack.com: one aiohttp session that speaks the web client's API.

Every call shape here comes from slacklet (core/network SlackApi.kt, ClientApi.kt,
core/auth InternalAuthApi.kt) and is pinned by relay/tests/fake_slack.py:
  * base https://slack.com/api/<method>
  * `Authorization: Bearer xoxc-…` and `Cookie: d=xoxd-…` (SlackAuthInterceptor.kt)
  * GET with query parameters, POST form-encoded, or POST JSON for the `client.*`,
    `activity.markRead/markUnread` and `search.modules` calls
  * 429 -> wait `Retry-After` (≤ 30 s) and retry at most twice (RateLimitInterceptor.kt)
  * `{"ok": false, "error": …}` -> SlackError
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass

import aiohttp

from .ratelimit import MAX_RETRIES, MAX_WAIT, SoftLimiter, retry_after
from .redact import redact

log = logging.getLogger("slackrelay.http")

# A browser-like agent: the web-client API answers browsers. VERIFY-LIVE (docs/VERIFY-LIVE.md).
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
AUTH_ERRORS = {"invalid_auth", "token_revoked", "account_inactive", "not_authed", "token_expired",
               "user_removed_from_team", "team_disabled"}
TIMEOUT = aiohttp.ClientTimeout(total=None, connect=10, sock_connect=10, sock_read=20)


class SlackError(Exception):
    def __init__(self, error: str, method: str = "", status: int = 200, retry: float | None = None):
        super().__init__(error)
        self.error, self.method, self.status, self.retry = error, method, status, retry

    @property
    def auth(self) -> bool:
        return self.error in AUTH_ERRORS


@dataclass
class Session:
    token: str = ""
    d: str = ""

    def headers(self) -> dict:
        h = {}
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        if self.d:
            h["Cookie"] = "d=" + self.d
        return h

    def __repr__(self) -> str:  # never print the session
        return "Session(token=%s, d=%s)" % ("set" if self.token else "-", "set" if self.d else "-")


def _form(params: dict) -> dict:
    out = {}
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, bool):
            out[k] = "true" if v else "false"
        elif isinstance(v, (list, dict)):
            out[k] = json.dumps(v, separators=(",", ":"))
        else:
            out[k] = str(v)
    return out


class SlackHttp:
    def __init__(self, base: str, session: Session | None = None, limiter: SoftLimiter | None = None):
        self.base = base if base.endswith("/") else base + "/"
        self.session = session or Session()
        self.limiter = limiter or SoftLimiter()
        self._http: aiohttp.ClientSession | None = None
        self.sleep = asyncio.sleep          # tests replace this

    async def close(self) -> None:
        if self._http is not None:
            await self._http.close()
            self._http = None

    def http(self) -> aiohttp.ClientSession:
        if self._http is None or self._http.closed:
            self._http = aiohttp.ClientSession(timeout=TIMEOUT, cookie_jar=aiohttp.DummyCookieJar())
        return self._http

    async def call(self, method: str, params: dict | None = None, mode: str = "form",
                   auth: bool = True) -> dict:
        data, _ = await self.call_raw(method, params, mode, auth)
        return data

    # why: a parser/loop whose branches mirror the Slack protocol; splitting it hides the flow
    async def call_raw(self, method: str, params: dict | None = None, mode: str = "form",  # NOSONAR
                       auth: bool = True) -> tuple[dict, list[str]]:
        """-> (json body, Set-Cookie headers). mode: get | form | json."""
        params = params or {}
        wait = self.limiter.delay(method)
        if wait > 0:
            await self.sleep(wait)
        headers = {"User-Agent": USER_AGENT}
        if auth:
            headers.update(self.session.headers())
        url = self.base + method
        attempt = 0
        while True:
            try:
                if mode == "get":
                    req = self.http().get(url, params=_form(params), headers=headers)
                elif mode == "json":
                    headers["Content-Type"] = "application/json; charset=utf-8"
                    body = {k: v for k, v in params.items() if v is not None}
                    req = self.http().post(url, data=json.dumps(body), headers=headers)
                else:
                    req = self.http().post(url, data=_form(params), headers=headers)
                async with req as r:
                    if r.status == 429 and attempt < MAX_RETRIES:
                        delay = retry_after(r.headers.get("Retry-After"))
                        if delay > MAX_WAIT:
                            raise SlackError("ratelimited", method, 429, delay)
                        attempt += 1
                        log.info("%s rate limited by Slack; retrying in %.1fs", method, delay)
                        await self.sleep(delay)
                        continue
                    if r.status == 429:
                        raise SlackError("ratelimited", method, 429, retry_after(r.headers.get("Retry-After")))
                    cookies = r.headers.getall("Set-Cookie", [])
                    try:
                        data = await r.json(content_type=None)
                    except (json.JSONDecodeError, aiohttp.ContentTypeError, UnicodeDecodeError):
                        raise SlackError("bad_response", method, r.status)
                    if not isinstance(data, dict):
                        raise SlackError("bad_response", method, r.status)
                    if r.status >= 500:
                        raise SlackError("slack_unavailable", method, r.status)
                    if not data.get("ok", False):
                        raise SlackError(str(data.get("error") or "unknown_error"), method, r.status)
                    return data, cookies
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                raise SlackError("network", method, 0) from RuntimeError(redact(e))

    async def put_bytes(self, url: str, data: bytes, filename: str) -> None:
        """files.getUploadURLExternal's upload_url takes the bytes as a plain POST body (the
        URL itself carries the authorization; no session headers are sent there)."""
        try:
            async with self.http().post(url, data=data, headers={"User-Agent": USER_AGENT,
                                                                  "Content-Type": "application/octet-stream"}) as r:
                if r.status >= 300:
                    raise SlackError("upload_failed", "upload", r.status)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise SlackError("network", "upload", 0) from RuntimeError(redact(e))


def d_cookie(set_cookies: list[str]) -> str | None:
    """The `d` session cookie from Set-Cookie headers (InternalSlackAuthenticator.dCookieFrom)."""
    for raw in set_cookies:
        for part in raw.split(";"):
            part = part.strip()
            if part.startswith("d="):
                v = part[2:]
                if v.strip():
                    return v
    return None
