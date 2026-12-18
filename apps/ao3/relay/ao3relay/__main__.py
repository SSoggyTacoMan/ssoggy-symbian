"""python -m ao3relay   (env: AO3RELAY_KEY required; AO3RELAY_DATA, AO3RELAY_HOST, AO3RELAY_PORT optional)"""
import os
import sys

from aiohttp import web

from .api import make_app
from .observability import init_sentry


def main():
    init_sentry()
    key = os.environ.get("AO3RELAY_KEY", "")
    if len(key) < 16:
        sys.exit("Set AO3RELAY_KEY to a random string of at least 16 characters (e.g. `openssl rand -hex 16`).")
    data = os.environ.get("AO3RELAY_DATA", os.path.expanduser("~/.local/share/ao3relay"))
    # 127.0.0.1 by default: nginx terminates TLS and is the only public face.
    host = os.environ.get("AO3RELAY_HOST", "127.0.0.1")
    port = int(os.environ.get("AO3RELAY_PORT", "8803"))
    print("ao3relay on http://%s:%d  (upload page: http://%s:%d/upload, data in %s)" % (host, port, host, port, data))
    web.run_app(make_app(data, key), host=host, port=port)


if __name__ == "__main__":
    main()
