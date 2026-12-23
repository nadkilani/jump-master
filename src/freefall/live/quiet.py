"""Which microphone audio goes to the live service: none while nobody speaks.

A service that bills what it hears bills silence too, and charges for it again
with every later turn (ai.google.dev/gemini-api/docs/live-api/best-practices,
read 23 December 2026). After `HOLD_S` without a voice the sound stays here.
It goes out again from the first voice, with the `PREROLL_S` before it, so the
first word is whole.

A wrong "voice" costs a few seconds of audio; a missed one loses a request.
So the test for a voice is a low one: a little above the quietest moment of
the last `FLOOR_S`, for `NEED` of the last `OF` blocks (a key press is shorter).
"""

from __future__ import annotations

import array
import math
from collections import deque

RATE = 24000  # what the client sends: PCM16 mono
BLOCK = RATE // 25  # 40 ms
HOLD_S = 10.0  # longer than any pause the service waits for, and than most people think
PREROLL_S = 1.0
FLOOR_S = 15.0
RATIO = 1.35  # times the room's own level
LEAST = 0.0004  # of full scale (-68 dB): below this nothing is a voice
NEED, OF = 3, 5


def levels(pcm: bytes) -> list[float]:
    """How loud each 40 ms is in the range of a voice, over full scale: the
    RMS of the step from the mean of four samples to the mean of the next four.
    The mean drops hiss, the step drops the rumble of a fan or a road (to a
    tenth at 100 Hz)."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    out = []
    for i in range(0, len(a), BLOCK):
        part = [sum(four) / 4 for four in zip(*(a[i + k : i + BLOCK : 4] for k in range(4)))]
        steps = [y - x for x, y in zip(part, part[1:])]
        out.append(math.sqrt(sum(x * x for x in steps) / max(1, len(steps))) / 32768)
    return out


class QuietGate:
    """Feed it every chunk in order. Time is counted in audio, not by a clock."""

    def __init__(self) -> None:
        self.open = True
        self._left = HOLD_S  # how much longer it stays open without a voice
        self._floor: deque[float] = deque(maxlen=round(FLOOR_S * RATE / BLOCK))
        self._recent: deque[bool] = deque(maxlen=OF)
        self._kept: deque[bytes] = deque()
        self._kept_bytes = 0

    def hear(self, pcm: bytes) -> list[bytes]:
        """The chunks to send now, oldest first; empty while it is quiet."""
        for level in levels(pcm):
            self._floor.append(level)
            self._recent.append(level > max(LEAST, RATIO * min(self._floor)))
        if sum(self._recent) >= NEED:
            self.open, self._left = True, HOLD_S
        elif self.open:
            self._left -= len(pcm) / 2 / RATE
            self.open = self._left > 0
        self._kept.append(pcm)
        self._kept_bytes += len(pcm)
        if self.open:
            out = list(self._kept)
            self._kept.clear()
            self._kept_bytes = 0
            return out
        while self._kept_bytes - len(self._kept[0]) >= PREROLL_S * RATE * 2:
            self._kept_bytes -= len(self._kept.popleft())
        return []

    def put_back(self, chunks: list[bytes]) -> None:
        """These did not go out: they are first when the next chunk comes."""
        self._kept.extendleft(reversed(chunks))
        self._kept_bytes += sum(map(len, chunks))

    def forget(self) -> None:
        """The microphone was muted: what was kept from before never goes out."""
        self._kept.clear()
        self._kept_bytes = 0
