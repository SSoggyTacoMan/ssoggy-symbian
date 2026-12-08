"""librespot `--onevent` program: hand the event to the relay over HTTP.

librespot runs this once per player event with the details in environment
variables (PLAYER_EVENT, TRACK_ID, POSITION_MS, ...). It must start fast and
never hang librespot, so it uses only the standard library and a short timeout.
"""

import json
import os
import sys
import urllib.request

KEYS = (
    "PLAYER_EVENT", "TRACK_ID", "URI", "NAME", "ARTISTS", "ALBUM", "ALBUM_ARTISTS",
    "COVERS", "DURATION_MS", "POSITION_MS", "VOLUME", "SHUFFLE", "REPEAT",
    "REPEAT_TRACK", "AUTO_PLAY", "SINK_STATUS", "USER_NAME", "CLIENT_NAME",
    "CLIENT_ID", "ITEM_TYPE", "IS_EXPLICIT",
)


def main() -> int:
    url = os.environ.get("SYMSPOT_HOOK_URL")
    key = os.environ.get("SYMSPOT_HOOK_KEY")
    if not url or not key:
        return 0
    event = {k: os.environ[k] for k in KEYS if k in os.environ}
    req = urllib.request.Request(
        url,
        data=json.dumps(event).encode(),
        headers={"Content-Type": "application/json", "X-Hook-Key": key},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=2).close()
    except OSError:
        pass  # the relay polls Spotify anyway; a lost event only costs latency
    return 0


if __name__ == "__main__":
    sys.exit(main())
