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
# connection gets, i.e. the phone's starting buffer.
LEAD = 2.0
# A client that falls this far behind (WLAN trouble) is dropped; it reconnects.
CLIENT_MAX_BEHIND = 8.0


@dataclass
class Chunk:
    data: bytes
    play_at: float  # monotonic time this chunk "plays", by the relay's clock


class StreamClosed(Exception):
    pass


class AudioClient:
    def __init__(self, epoch: int) -> None:
        self.epoch = epoch
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.queued_bytes = 0
        self.closed = False

    def put(self, data: bytes) -> bool:
        if self.closed:
            return False
        if self.queued_bytes > CLIENT_MAX_BEHIND * BYTES_PER_SECOND:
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
                self.clients.discard(client)
        ahead = self._play_clock - now - LEAD
        if ahead > 0:
            await self._sleep(ahead)

    def _trim(self, now: float) -> None:
        while self._recent and self._recent[0].play_at + len(self._recent[0].data) / BYTES_PER_SECOND < now:
            self._recent.popleft()

    # --- consumer side (phone connections) --------------------------------
    def connect(self) -> AudioClient:
        client = AudioClient(self.epoch)
        self._trim(self._clock())
        for chunk in self._recent:
            client.put(chunk.data)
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
