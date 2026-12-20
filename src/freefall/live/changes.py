"""Session-local changes. Keep regions and fixed status categories, never screen text."""

import re
from collections import deque

from ..types import Frame

# Exact labels only. A field, a button, or part of a longer sentence is not a status.
_EXPORT_LABELS = {
    "exporting": "exporting",
    "exporting...": "exporting",
    "exporting…": "exporting",
    "export complete": "export_complete",
    "export completed": "export_complete",
    "export verified": "export_complete",
    "export complete — ready": "export_complete",
    "export completed — ready": "export_complete",
    "export verified — ready": "export_complete",
    "export failed": "export_failed",
    "export canceled": "export_cancelled",
    "export cancelled": "export_cancelled",
    "replace existing file?": "overwrite_question",
    "replace existing report?": "overwrite_question",
    "overwrite existing file?": "overwrite_question",
}
_ERROR_CODE = re.compile(r"export failed \(0x[0-9a-f]{8}\)")


def export_label(entries) -> str | None:
    seen = set()
    for entry in entries:
        if entry.get("role") != "text":
            continue
        label = (entry.get("title") or entry.get("label") or "").strip().lower()
        if _ERROR_CODE.fullmatch(label):
            label = "export failed"
        category = _EXPORT_LABELS.get(label) or _EXPORT_LABELS.get(label.removesuffix("."))
        if category:
            seen.add(category)
    if len(seen) > 1:
        return "conflicting_labels"
    return next(iter(seen), None)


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
        self.labels: deque[tuple[float, str]] = deque(maxlen=12)
        self.clear()

    def clear(self) -> None:
        self.events.clear()
        self.labels.clear()
        self.current_label = None
        self.app = None
        self.scope = None
        self.thumb = None
        self.last = None

    def expire(self, now: float) -> None:
        if self.last is not None and now - self.last >= self.seconds:
            self.clear()
        while self.events and now - self.events[0][0] >= self.seconds:
            self.events.popleft()
        while self.labels and now - self.labels[0][0] >= self.seconds:
            self.labels.popleft()
        if not self.labels:
            self.current_label = None

    def observe_labels(self, scope: tuple, app: str, now: float, entries) -> None:
        """Classify visible text from the client's validated table for this shared app."""
        self.expire(now)
        if self.scope not in (None, scope) or self.app not in (None, app):
            self.clear()
        self.scope, self.app = scope, app
        label = export_label(entries)
        if label is not None and label != self.current_label:
            self.labels.append((now, label))
        self.current_label = label

    def recent_labels(self, now: float) -> list[dict]:
        self.expire(now)
        return [{"age_ms": round(1000 * (now - at)), "label": label} for at, label in self.labels if at <= now]

    def observe(self, frame: Frame, thumb, box) -> None:
        self.expire(frame.t)
        if self.scope != view(frame) or (self.last is not None and frame.t < self.last):
            self.clear()
        if self.thumb is not None and box is not None:
            self.events.append((frame.t, region((frame.width, frame.height), box)))
        self.scope = view(frame)
        self.thumb = thumb
        self.last = frame.t

    def recent(self, now: float) -> list[dict]:
        self.expire(now)
        return [
            {"age_ms": round(1000 * (now - at)), "region": area}
            for at, area in list(self.events)[-12:]
            if 0 <= now - at < self.seconds
        ]
