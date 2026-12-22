"""A short, session-local record of where pixels changed, never what they said."""

from collections import deque

from ..types import Frame


def pending_metadata(frame: Frame) -> bool:
    # Client JPEGs arrive with a provisional display. Local frames are complete.
    return "client_ts" in frame.meta and not frame.meta.get("meta_received")


def view(frame: Frame) -> tuple:
    display = frame.display.display_id if frame.display else frame.meta.get("display")
    area = frame.meta.get("region")
    crop = None
    if area is not None:
        # Do not retain arbitrary metadata. An invalid crop cannot match another frame.
        if isinstance(area, list) and len(area) == 4 and all(type(v) in (int, float) for v in area):
            crop = tuple(area)
        else:
            crop = object()
    return display, frame.width, frame.height, crop, frame.meta.get("hold_generation", 0)


def region(size: tuple[int, int], box: tuple[int, int, int, int]) -> str:
    width, height = size
    left, top, right, bottom = box
    if right - left > width / 2 or bottom - top > height / 2:
        return "wide area"
    row = min(2, (top + bottom) * 3 // (2 * height))
    column = min(2, (left + right) * 3 // (2 * width))
    return ("top", "middle", "bottom")[row] + " " + ("left", "center", "right")[column]


class ChangeMemory:
    """Keep a single comparison thumbnail and bounded, coarse observations.

    The observer and readers run on the session loop. Only decoding leaves it.
    """

    seconds = 30

    def __init__(self):
        self.events: deque[tuple[float, str]] = deque(maxlen=120)
        self.clear()

    def clear(self) -> None:
        self.events.clear()
        self.scope = None
        self.thumb = None
        self.last = None
        self.last_seq = None

    def expire(self, now: float) -> None:
        if self.last is not None and now - self.last >= self.seconds:
            self.clear()
        while self.events and now - self.events[0][0] >= self.seconds:
            self.events.popleft()

    def observe(self, frame: Frame, thumb, box) -> None:
        self.expire(frame.t)
        if self.scope != view(frame) or (self.last is not None and frame.t < self.last):
            self.clear()
        if self.thumb is not None and box is not None:
            self.events.append((frame.t, region((frame.width, frame.height), box)))
        self.scope = view(frame)
        self.thumb = thumb
        self.last = frame.t
        self.last_seq = frame.seq

    def recent(self, now: float) -> list[dict]:
        self.expire(now)
        return [
            {"age_ms": round(1000 * (now - at)), "region": area}
            for at, area in list(self.events)[-12:]
            if 0 <= now - at < self.seconds
        ]
