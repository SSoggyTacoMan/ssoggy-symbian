"""Live audio from librespot to the phone.

librespot's `pipe` backend writes raw PCM (signed 16-bit little-endian,
44.1 kHz, stereo) as fast as it is read. If we read as fast as possible it
would race through the song, and Spotify's idea of the position would be
wrong. So `AudioHub.feed` paces the reading to real time, letting librespot
run at most `LEAD` seconds ahead of the clock.

Every phone connection gets a queue. A new connection first gets the audio
that is "ahead of the clock" (up to `LEAD` seconds) at once, so playback
starts quickly, then live audio.

Skips and seeks bump the *epoch*: the queued audio is dropped and every open
stream ends. The phone sees the new epoch in `/v1/state`, throws away its own
buffer and reconnects, so you hear the change within about a second instead
of after the buffered audio plays out.
"""

from __future__ import annotations

import asyncio
import collections
import logging
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)

SAMPLE_RATE = 44100
CHANNELS = 2
BYTES_PER_SECOND = SAMPLE_RATE * CHANNELS * 2
FRAME = CHANNELS * 2
# How far librespot may run ahead of real time. This is also the burst a new
# connection gets, i.e. the phone's starting buffer. Defaults: each account can
# change both (quality.py, GET/POST /v1/quality).
LEAD = 2.0
# A client that falls this far behind (WLAN trouble) is dropped; it reconnects.
CLIENT_MAX_BEHIND = 8.0
# How long a dropped stream keeps the state's `degraded` at "fell_behind".
DROP_MEMORY = 30.0


@dataclass
class Chunk:
    data: bytes
    play_at: float  # monotonic time this chunk "plays", by the relay's clock


class StreamClosed(Exception):
    pass


class AudioClient:
    def __init__(self, epoch: int, max_behind: float = CLIENT_MAX_BEHIND) -> None:
        self.epoch = epoch
        self.max_behind = max_behind
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.queued_bytes = 0
        self.closed = False
        self.fell_behind = False
        self.fmt = "pcm"
        self.kbps = 0
        self.seq = 0

    def put(self, data: bytes) -> bool:
        if self.closed:
            return False
        if self.queued_bytes > self.max_behind * BYTES_PER_SECOND:
            self.fell_behind = True
            self.close()
            return False
        self.queue.put_nowait(data)
        self.queued_bytes += len(data)
        return True

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.queue.put_nowait(None)

    async def get(self) -> bytes:
        data = await self.queue.get()
        if data is None:
            raise StreamClosed
        self.queued_bytes -= len(data)
        return data


class AudioHub:
    def __init__(self, clock=time.monotonic, sleep=asyncio.sleep) -> None:
        self._clock = clock
        self._sleep = sleep
        self.epoch = 0
        self.clients: set[AudioClient] = set()
        self._recent: collections.deque[Chunk] = collections.deque()
        self._play_clock = 0.0
        self._partial = b""
        self.last_data = 0.0
        self.bytes_in = 0
        self.lead = LEAD
        self.max_behind = CLIENT_MAX_BEHIND
        # For the phone's state (stream_stats): connections since start, and how
        # many were dropped for falling behind.
        self.connects = 0
        self.dropped_behind = 0
        self.last_drop = -1e9

    # --- producer side (librespot's stdout) ---------------------------------
    async def feed(self, data: bytes) -> None:
        """Take PCM from librespot; returns when it's time to read more."""
        if not data:
            return
        data = self._partial + data
        cut = len(data) - len(data) % FRAME
        data, self._partial = data[:cut], data[cut:]
        if not data:
            return
        now = self._clock()
        self.last_data = now
        self.bytes_in += len(data)
        duration = len(data) / BYTES_PER_SECOND
        # After a pause the clock restarts from now, so a resumed song gets
        # its LEAD burst again instead of being slowed to catch up.
        self._play_clock = max(self._play_clock, now) + duration
        chunk = Chunk(data, self._play_clock - duration)
        self._recent.append(chunk)
        self._trim(now)
        for client in list(self.clients):
            if not client.put(data):
                if client.fell_behind:
                    self.dropped_behind += 1
                    self.last_drop = now
                self.clients.discard(client)
        ahead = self._play_clock - now - self.lead
        if ahead > 0:
            await self._sleep(ahead)

    def _trim(self, now: float) -> None:
        while self._recent and self._recent[0].play_at + len(self._recent[0].data) / BYTES_PER_SECOND < now:
            self._recent.popleft()

    # --- consumer side (phone connections) --------------------------------
    def connect(self, fmt: str = "pcm", kbps: int = 0) -> AudioClient:
        client = AudioClient(self.epoch, self.max_behind)
        client.fmt, client.kbps = fmt, kbps
        self.connects += 1
        client.seq = self.connects
        self._trim(self._clock())
        # Preload the newest suffix that fits the lag budget: with a long lead the
        # retained burst can exceed max_behind, and put() would close the new
        # client for "falling behind" before it ever played. Taking the oldest
        # chunks instead would leave a gap before the live ones that follow.
        budget = self.max_behind * BYTES_PER_SECOND
        suffix: list[bytes] = []
        total = 0
        for chunk in reversed(self._recent):
            if total + len(chunk.data) > budget:
                break
            suffix.append(chunk.data)
            total += len(chunk.data)
        for data in reversed(suffix):
            if not client.put(data):
                break
        self.clients.add(client)
        return client

    def disconnect(self, client: AudioClient) -> None:
        client.close()
        self.clients.discard(client)

    def new_epoch(self, reason: str) -> int:
        """Drop buffered audio and end all streams (after a skip or seek)."""
        self.epoch += 1
        log.info("audio epoch %d (%s)", self.epoch, reason)
        self._recent.clear()
        self._play_clock = self._clock()
        for client in list(self.clients):
            client.close()
        self.clients.clear()
        return self.epoch

    @property
    def flowing(self) -> bool:
        return self._clock() - self.last_data < 1.0

    def configure(self, lead: float, max_behind: float) -> None:
        self.lead, self.max_behind = lead, max_behind

    def stats(self, playing_here: bool) -> dict:
        """What the phone's state shows about its stream. `degraded` names one reason, or ""."""
        clients = list(self.clients)
        newest = max(clients, key=lambda c: c.seq) if clients else None
        degraded = ""
        if playing_here and not self.flowing:
            degraded = "no_audio"        # librespot isn't producing (or the song is loading)
        elif playing_here and not clients:
            degraded = "no_listener"     # nothing is connected to /v1/stream
        elif self._clock() - self.last_drop < DROP_MEMORY:
            degraded = "fell_behind"     # a stream was dropped for lagging (weak WLAN/3G) lately
        return {
            "format": newest.fmt if newest else "",
            "kbps": newest.kbps if newest else 0,
            "clients": len(clients),
            "connects": self.connects,
            "dropped_behind": self.dropped_behind,
            "lead_s": self.lead,
            "max_behind_s": self.max_behind,
            "degraded": degraded,
        }
