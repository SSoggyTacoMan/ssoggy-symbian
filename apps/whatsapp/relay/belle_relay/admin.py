"""Admin CLI. Run on the server:  docker compose exec relay python -m belle_relay.admin <command>

  invite <name>    one-time 9-digit code for a friend's phone (easiest: they type it in the app);
                   for an existing name it sets their phone up again with a fresh key
  issue <name>     create a long key instead (printed once, store it nowhere else)
  revoke <name>    cut the key off at once (open long-polls included)
  list             users, link state, sends today, strikes in the last hour
  strikes [name]   recent rate-limit refusals
  unlink <name>    log the user's WhatsApp out of the gateway and drop their cache
  reset-cooldown <name>
"""

from __future__ import annotations

import asyncio
import shutil
import sys
import time

from . import config
from .db import DB
from .openwa import OpenWA, OpenWAError


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    settings = config.load()
    db = DB(settings.db_path)
    cmd, args = argv[0], argv[1:]
    now = int(time.time())

    def need_user():
        if not args:
            raise SystemExit(f"usage: {cmd} <name>")
        u = db.user_by_name(args[0])
        if not u:
            raise SystemExit(f"no user named {args[0]!r}")
        return u

    if cmd == "invite":
        if not args:
            raise SystemExit("usage: invite <name>")
        u = db.user_by_name(args[0])
        if u and u["revoked"]:
            raise SystemExit(f"{args[0]!r} is revoked; pick another name")
        code = db.invite(args[0])
        again = " (their old key stops working once it is used)" if u else ""
        print(f"Invite for {args[0]}{again}, valid 7 days, works once:\n\n  {code[:3]} {code[3:6]} {code[6:]}\n\n"
              "Give it to them in person. In Symchat they type it on the first screen, or, if the app already\n"
              "signed up by itself, under Settings > Server and key.\n")
    elif cmd == "issue":
        if not args:
            raise SystemExit("usage: issue <name>")
        if db.user_by_name(args[0]):
            raise SystemExit(f"{args[0]!r} already exists (revoke it first, or pick another name)")
        key = db.issue(args[0])
        print(f"Key for {args[0]} (shown once, give it to them in person):\n\n  {key}\n")
    elif cmd == "revoke":
        u = need_user()
        db.x("UPDATE users SET revoked=1 WHERE id=?", (u["id"],))
        print(f"revoked {u['name']}")
    elif cmd == "list":
        print(f"{'name':16} {'state':11} {'revoked':8} {'sends/24h':10} {'strikes/1h':10}")
        for u in db.q("SELECT * FROM users ORDER BY id"):
            sends = db.one("SELECT COUNT(*) n FROM sends WHERE user_id=? AND ts>?", (u["id"], now - 86400))["n"]
            strikes = db.one("SELECT COUNT(*) n FROM strikes WHERE user_id=? AND ts>?", (u["id"], now - 3600))["n"]
            print(f"{u['name']:16} {u['state']:11} {('yes' if u['revoked'] else 'no'):8} {sends:<10} {strikes:<10}")
    elif cmd == "strikes":
        sql, a = "SELECT u.name, s.ts, s.reason FROM strikes s JOIN users u ON u.id=s.user_id", []
        if args:
            sql += " WHERE u.name=?"
            a.append(args[0])
        for r in db.q(sql + " ORDER BY s.ts DESC LIMIT 50", a):
            print(time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"])), r["name"], r["reason"])
    elif cmd == "unlink":
        u = need_user()
        if u["session_id"]:
            async def go() -> None:
                wa = OpenWA(settings.openwa_url, settings.openwa_key)
                try:
                    await wa.logout(u["session_id"])
                except OpenWAError as e:
                    print(f"gateway: {e}")
                finally:
                    await wa.close()
            asyncio.run(go())
        db.x("DELETE FROM chats WHERE user_id=?", (u["id"],))
        db.x("DELETE FROM messages WHERE user_id=?", (u["id"],))
        db.x("UPDATE users SET state='unlinked' WHERE id=?", (u["id"],))
        shutil.rmtree(settings.media_dir / str(u["id"]), ignore_errors=True)
        print(f"unlinked {u['name']}")
    elif cmd == "reset-cooldown":
        u = need_user()
        db.x("UPDATE users SET cooldown_until=0 WHERE id=?", (u["id"],))
        db.x("DELETE FROM strikes WHERE user_id=?", (u["id"],))
        print(f"cool-down cleared for {u['name']}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
