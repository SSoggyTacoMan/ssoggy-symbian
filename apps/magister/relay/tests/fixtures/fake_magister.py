"""A stand-in for every Magister host the relay talks to: login, discovery, the school's API and file storage.

The API answers come from symmagister_relay.demo.DemoSchool (synthetic data in Magister's raw
shapes, as far as those are known: docs/VERIFY-LIVE.md). Around that this server is strict: it
checks the PKCE verifier, uses a code and a refresh token once, and refuses a wrong bearer, so
the tests pin what the relay sends. `fail` queues faults.

By hand, in relay/:
    .venv/bin/python tests/fixtures/fake_magister.py --port 8799
    SYMMAGISTER_FAKE_UPSTREAM=http://127.0.0.1:8799 .venv/bin/python -m symmagister_relay --local
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import itertools
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urlsplit

from aiohttp import web

from symmagister_relay.demo import DemoSchool

CLIENT, REDIRECT = "M6LOAPP", "m6loapp://oauth2redirect/"
SCOPES = "openid profile offline_access magister.mobile magister.ecs"


@dataclass
class Call:
    method: str
    path: str
    query: dict
    body: dict | None = None


@dataclass
class FakeMagister:
    school: DemoSchool = field(default_factory=DemoSchool)
    base: str = ""
    api_href: str = "/api"                 # what host-meta adds to the address: live it may be "/" or "/api"
    expires_in: int = 3600
    rotate: bool = True                    # does a refresh hand out a new refresh token?
    calls: list[Call] = field(default_factory=list)
    token_calls: list[dict] = field(default_factory=list)
    fail: dict[str, list[tuple[int, object]]] = field(default_factory=dict)     # path part -> answers to give first
    file_headers: list[dict] = field(default_factory=list)
    access: str = ""
    refresh: str = ""
    grants: dict[str, str] = field(default_factory=dict)        # code -> PKCE challenge
    _numbers: itertools.count = field(default_factory=lambda: itertools.count(1))

    # ---------------------------------------------------------------- for tests
    def browser(self, url: str) -> str:
        """The user signs in at the authorize address; the address their browser ends on."""
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == self.base + "/connect/authorize"
        return self._grant({k: v[0] for k, v in parse_qs(parts.query, strict_parsing=True).items()})

    def _grant(self, q: dict) -> str:
        assert (q["client_id"], q["redirect_uri"], q["scope"]) == (CLIENT, REDIRECT, SCOPES)
        assert (q["response_type"], q["code_challenge_method"]) == ("code id_token", "S256")
        code = f"FAKECODE{next(self._numbers):024d}-1"
        self.grants[code] = q["code_challenge"]
        return REDIRECT + "#" + urlencode({"code": code, "id_token": "fake-id-token", "scope": SCOPES,
                                           "state": q["state"], "session_state": "fake.session"})

    def of(self, part: str) -> list[Call]:
        return [c for c in self.calls if part in c.path]

    def revoke_access(self) -> None:
        """The access token stops working before its time."""
        self.access = "revoked"

    # ---------------------------------------------------------------- accounts.magister.net
    async def authorize(self, request: web.Request) -> web.Response:
        return web.Response(status=302, headers={"Location": self._grant(dict(request.query))})

    async def token(self, request: web.Request) -> web.Response:
        form = dict(await request.post())
        self.token_calls.append(form)
        fault = self._fault("connect/token")
        if fault:
            return fault
        if form.get("client_id") != CLIENT:
            return web.json_response({"error": "invalid_client"}, status=400)
        if form.get("grant_type") == "authorization_code":
            verifier = form.get("code_verifier", "")
            made = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            good = self.grants.pop(form.get("code"), None) == made and form.get("redirect_uri") == REDIRECT
        else:
            good = form.get("grant_type") == "refresh_token" and form.get("refresh_token") == self.refresh != ""
        if not good:
            return web.json_response({"error": "invalid_grant"}, status=400)
        n = next(self._numbers)
        self.access = f"fake-access-{n}"
        answer = {"access_token": self.access, "token_type": "Bearer", "expires_in": self.expires_in,
                  "scope": SCOPES, "id_token": "fake-id-token"}
        if self.rotate or not self.refresh:
            self.refresh = answer["refresh_token"] = f"fake-refresh-{n}"
        return web.json_response(answer)

    # ---------------------------------------------------------------- magister.net and <school>.magister.net
    def _fault(self, path: str) -> web.Response | None:
        for part, answers in self.fail.items():
            if part in path and answers:
                status, body = answers.pop(0)
                return web.json_response(body, status=status) if not isinstance(body, str) else web.Response(
                    status=status, text=body)
        return None

    def _refused(self, request: web.Request) -> web.Response | None:
        if self.access and request.headers.get("Authorization") == f"Bearer {self.access}":
            return None
        return web.Response(status=401, text="SecurityToken Expired")

    async def host_meta(self, request: web.Request) -> web.Response:
        if request.query.get("rel") != "magister-api":
            return web.Response(status=400)
        return self._refused(request) or web.json_response({"links": [{"rel": "magister-api",
                                                                      "href": self.base + self.api_href}]})

    async def api(self, request: web.Request) -> web.Response:
        path = request.match_info["path"]
        body = await request.json() if request.can_read_body else None
        self.calls.append(Call(request.method, path, dict(request.query), body))
        refused = self._fault(path) or self._refused(request)
        if refused:
            return refused
        parts = path.split("/")
        if parts[:2] == ["berichten", "bijlagen"] and parts[3:] == ["download"]:
            assert request.query["redirect_type"] == "body"
            return web.json_response({"location": f"{self.base}/files/{parts[2]}?sig=fake"})
        status, answer = self.school.respond(request.method, path, dict(request.query), body)
        return web.Response(status=status) if answer is None else web.json_response(answer, status=status)

    async def file(self, request: web.Request) -> web.Response:
        self.file_headers.append(dict(request.headers))
        mime, data = self.school.files[int(request.match_info["id"])]
        return web.Response(body=data, content_type=mime)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/connect/authorize", self.authorize)
        app.router.add_post("/connect/token", self.token)
        app.router.add_get("/.well-known/host-meta.json", self.host_meta)
        app.router.add_route("*", "/api/{path:.+}", self.api)
        app.router.add_get("/files/{id}", self.file)
        return app


def main() -> None:
    ap = argparse.ArgumentParser(description="Fake Magister for trying the relay by hand")
    ap.add_argument("--port", type=int, default=8799)
    args = ap.parse_args()
    fake = FakeMagister(DemoSchool(time.time), base=f"http://127.0.0.1:{args.port}")
    web.run_app(fake.app(), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
