"""Admin CLI. Run on the server:  docker compose exec relay python -m belle_relay.admin <command>

  invite <name>    one-time 9-digit code for a friend's phone (easiest: they type it in the app);
                   for an existing name it sets their phone up again with a fresh key
  issue <name>     create a long key instead (printed once, store it nowhere else)
  revoke <name>    cut the key off at once (open long-polls included)
  list             users, link state, sends today, strikes in the last hour
  strikes [name]   recent rate-limit refusals
  unlink <name>    log the user's WhatsApp out of the gateway and drop their cache
  reset-cooldown <name>
  approve <CODE> [name]   let a phone in that shows a pairing code (Symchat: "Pair this phone instead");
                   an existing name gets a fresh key, like invite
  pairs            open pairing requests: age, address, approved or waiting
  status           relay and gateway health: versions, ffmpeg, uptime, disk, sessions, last webhook
  watch [name]     signs of ban risk per user: logouts, disconnects, refused sends, sends today
  sends on|off     the global kill switch: off stops every send to WhatsApp at once (no restart)
  slow <name> on|off   stricter send limits for one user (10 s apart, 20 an hour, 100 a day)
  backup <file> [--slim] [--media]
                   consistent copy of the database while the relay runs; --slim leaves out the
                   message cache, --media also writes <file>.media.tar.gz. Holds key hashes and
                   webhook secrets: keep it like .env (see gateway/README.md, "Backups")
"""

from __future__ import annotations

import asyncio
import shutil
import sys
import tarfile
import time
from pathlib import Path

from . import __version__, config, limits, pairing
from .db import DB
from .openwa import OpenWA, OpenWAError

# When `watch` and `status` call a user's number at risk. Conservative on purpose: one logout is already a sign.
RISK_LOGOUTS_7D = 1
RISK_DISCONNECTS_24H = 5
RISK_REFUSED_24H = 20
RISK_DAILY_SHARE = 0.8      # of limits.PER_DAY


def risk_notes(c: dict[str, int], sends_day: int, logouts_week: int) -> list[str]:
    """Plain-language warnings for one user, from the watch counts of the last 24 h (`c`)."""
    notes = []
    if logouts_week >= RISK_LOGOUTS_7D:
        notes.append(f"WhatsApp ended the session {logouts_week}x in 7 days: stop sending, check WhatsApp on the phone")
    if c.get("disconnect", 0) >= RISK_DISCONNECTS_24H:
        notes.append(f"{c['disconnect']} disconnects in 24 h")
    if c.get("refused", 0) >= RISK_REFUSED_24H:
        notes.append(f"{c['refused']} sends refused by the relay limits in 24 h")
    if sends_day >= RISK_DAILY_SHARE * limits.PER_DAY:
        notes.append(f"{sends_day} sends in 24 h (cap {limits.PER_DAY})")
    return notes


def ago(ts: int, now: int) -> str:
    if not ts:
        return "never"
    d = max(0, now - ts)
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if d >= size:
            return f"{d // size}{unit} ago"
    return f"{d}s ago"


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def sends_paused(settings: config.Settings, db: DB) -> bool:
    return not settings.sends or db.meta("sends") == "off"


def watch_rows(db: DB, now: int, name: str | None = None) -> list[dict]:
    sql, a = "SELECT * FROM users WHERE revoked=0", []
    if name:
        sql, a = "SELECT * FROM users WHERE name=?", [name]
    rows = []
    for u in map(dict, db.q(sql + " ORDER BY id", a)):
        c = db.watch_counts(u["id"], now - 86400)
        week = db.watch_counts(u["id"], now - 7 * 86400).get("logout", 0)
        sends = db.one("SELECT COUNT(*) n FROM sends WHERE user_id=? AND ts>?", (u["id"], now - 86400))["n"]
        rows.append({"name": u["name"], "state": u["state"], "slow": bool(u["slow"]), "sends": sends,
                     "refused": c.get("refused", 0), "disconnects": c.get("disconnect", 0), "logouts7d": week,
                     "last_hook": u["last_hook"], "notes": risk_notes(c, sends, week)})
    return rows


def status_lines(settings: config.Settings, db: DB, gateway: dict | None, now: int) -> list[str]:
    """`admin status`. No keys, no numbers: safe to paste into an issue."""
    started = int(db.meta("started", "0") or 0)
    size = sum(p.stat().st_size for p in (settings.db_path, settings.db_path.with_name("relay.db-wal")) if p.exists())
    disk = shutil.disk_usage(settings.data_dir)
    media = sum(f.stat().st_size for f in settings.media_dir.rglob("*") if f.is_file()) if settings.media_dir.exists() else 0
    if gateway is None:
        gw = "not reachable"
    else:
        gw = f"{gateway.get('status', '?')}, version {gateway.get('version', 'unknown')}, engine {gateway.get('engine', 'unknown')}"
    lines = [
        f"relay      {__version__} (database written by {db.meta('version', '?')}), up since {ago(started, now)}",
        f"gateway    {gw}",
        f"ffmpeg     {'yes' if shutil.which('ffmpeg') else 'MISSING: voice notes and stickers will fail'}",
        f"sending    {'PAUSED (admin sends on / RELAY_SENDS)' if sends_paused(settings, db) else 'on'}",
        f"signup     {settings.signup}, {db.one('SELECT COUNT(*) n FROM users WHERE revoked=0')['n']} of {settings.max_users} users",
        f"database   {human(size)}, media cache {human(media)}, free disk {human(disk.free)} of {human(disk.total)}",
    ]
    if disk.free < 1024 ** 3:
        lines.append("WARNING    less than 1 GB free on the data disk")
    lines.append("")
    lines.append(f"{'name':16} {'state':11} {'last webhook':13} {'sends/24h':9} {'slow':4}")
    for r in watch_rows(db, now):
        lines.append(f"{r['name']:16} {r['state']:11} {ago(r['last_hook'], now):13} {r['sends']:<9} {'yes' if r['slow'] else 'no':4}")
        for n in r["notes"]:
            lines.append(f"  ! {n}")
    return lines


def backup(settings: config.Settings, db: DB, dest: Path, slim: bool = False, media: bool = False) -> list[Path]:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    db.backup_to(dest, slim=slim)
    out = [dest]
    if media and settings.media_dir.exists():
        tar = dest.with_name(dest.name + ".media.tar.gz")
        with tarfile.open(tar, "w:gz") as t:
            t.add(settings.media_dir, arcname="media")
        tar.chmod(0o600)
        out.append(tar)
    return out


async def gateway_health(settings: config.Settings) -> dict | None:
    wa = OpenWA(settings.openwa_url, settings.openwa_key)
    try:
        return await wa.health()
    except OpenWAError:
        return None
    finally:
        await wa.close()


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
    elif cmd == "status":
        print("\n".join(status_lines(settings, db, asyncio.run(gateway_health(settings)), now)))
    elif cmd == "watch":
        rows = watch_rows(db, now, args[0] if args else None)
        if args and not rows:
            raise SystemExit(f"no user named {args[0]!r}")
        print(f"{'name':16} {'sends/24h':9} {'refused':7} {'disconn':7} {'logout/7d':9} {'slow':4}")
        for r in rows:
            print(f"{r['name']:16} {r['sends']:<9} {r['refused']:<7} {r['disconnects']:<7} {r['logouts7d']:<9} "
                  f"{'yes' if r['slow'] else 'no':4}")
            for n in r["notes"]:
                print(f"  ! {n}")
        if not any(r["notes"] for r in rows):
            print("\nno warnings")
    elif cmd == "sends":
        if not args or args[0] not in ("on", "off"):
            print(f"sending is {'paused' if sends_paused(settings, db) else 'on'}; usage: sends on|off")
            return 0 if not args else 2
        db.set_meta("sends", args[0])
        if args[0] == "on" and not settings.sends:
            print("note: RELAY_SENDS=off is set in the environment; sending stays paused until it is removed")
        print(f"sending {'paused for everyone' if args[0] == 'off' else 'on'}")
    elif cmd == "slow":
        u = need_user()
        if len(args) < 2 or args[1] not in ("on", "off"):
            raise SystemExit("usage: slow <name> on|off")
        db.x("UPDATE users SET slow=? WHERE id=?", (1 if args[1] == "on" else 0, u["id"]))
        print(f"slow mode {args[1]} for {u['name']}")
    elif cmd == "backup":
        files = [a for a in args if not a.startswith("--")]
        if len(files) != 1:
            raise SystemExit("usage: backup <file> [--slim] [--media]")
        for f in backup(settings, db, Path(files[0]), slim="--slim" in args, media="--media" in args):
            print(f"wrote {f} ({human(f.stat().st_size)})")
    elif cmd == "approve":
        if not args:
            raise SystemExit("usage: approve <CODE> [name]")
        pairing.ensure(db)
        try:
            name = pairing.approve(db, args[0], args[1] if len(args) > 1 else None)
        except ValueError as e:
            raise SystemExit(str(e))
        if name is None:
            print("no such pairing code (wrong, or older than 15 minutes); `pairs` lists the open ones")
            return 1
        print(f"approved as {name}: the phone picks up its key within a few seconds")
    elif cmd == "pairs":
        pairing.ensure(db)
        rows = pairing.pending(db)
        if not rows:
            print("no open pairing requests")
        for r in rows:
            print(f"{ago(now - r['age'], now):10} from {r['ip'] or '?':15} {('approved as ' + r['approved']) if r['approved'] else 'waiting'}")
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
