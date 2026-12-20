"""Session-local changes. Keep regions and fixed status categories, never screen text."""

from collections import deque
from dataclasses import dataclass
import re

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
_CONNECTION_LABELS = {
    "connection dropped": "connection_dropped",
    "connection lost": "connection_dropped",
    "disconnected": "connection_dropped",
    "offline": "connection_dropped",
    "reconnecting": "reconnecting",
    "reconnecting...": "reconnecting",
    "reconnecting…": "reconnecting",
    "connected": "connected",
    "reconnected": "connected",
    "back online": "connected",
}
_STATE_LABELS = {
    "working": "working",
    "working...": "working",
    "working…": "working",
    "error": "error",
    "ready": "ready",
}
_STATUS_LABELS = _EXPORT_LABELS | _CONNECTION_LABELS | _STATE_LABELS
_ERROR_CODE = re.compile(r"export failed \(0x[0-9a-f]{8}\)")


@dataclass(slots=True)
class _VisualEvent:
    at: float
    region: str
    seq: int | None
    order: int


@dataclass(slots=True)
class _LabelEvent:
    at: float
    label: str
    label_region: str | None
    ambiguous_location: bool
    seq: int | None
    order: int
    cleared_at: float | None = None


def _valid_seq(value) -> int | None:
    return value if type(value) is int and value > 0 else None


def entry_region(entry: dict, size: tuple[int, int] | None) -> str | None:
    if size is None:
        return None
    width, height = size
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        return None
    x, y, w, h = entry.get("x"), entry.get("y"), entry.get("w"), entry.get("h")
    if type(x) is not int or type(y) is not int or type(w) is not int or type(h) is not int:
        return None
    if w <= 0 or h <= 0:
        return None
    left = max(0, x)
    top = max(0, y)
    right = min(width, x + w)
    bottom = min(height, y + h)
    if right <= left or bottom <= top:
        return None
    return region((width, height), (left, top, right, bottom))


def status_observation(entries, size: tuple[int, int] | None = None) -> tuple[str | None, str | None, bool]:
    """Classify visible status text into (category, coarse_region, ambiguous_location)."""
    seen: set[str] = set()
    regions: set[str] = set()
    unlocated = False
    for entry in entries:
        if entry.get("role") != "text":
            continue
        label = (entry.get("title") or entry.get("label") or "").strip().lower()
        if _ERROR_CODE.fullmatch(label):
            label = "export failed"
        category = _STATUS_LABELS.get(label) or _STATUS_LABELS.get(label.removesuffix("."))
        if not category:
            continue
        seen.add(category)
        area = entry_region(entry, size)
        if area is None or area == "wide area":
            unlocated = True
        else:
            regions.add(area)
    if len(seen) > 1:
        return "conflicting_labels", None, True
    category = next(iter(seen), None)
    if category is None:
        return None, None, False
    if len(regions) > 1:
        return category, None, True
    if unlocated or len(regions) != 1:
        return category, None, False
    return category, next(iter(regions)), False


def export_label(entries) -> str | None:
    return status_observation(entries)[0]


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
    row = max(0, min(2, (top + bottom) * 3 // (2 * height)))
    column = max(0, min(2, (left + right) * 3 // (2 * width)))
    return ("top", "middle", "bottom")[row] + " " + ("left", "center", "right")[column]


class ChangeMemory:
    """Keep a single comparison thumbnail and bounded, coarse observations.

    The observer and readers run on the session loop. Only decoding leaves it.
    """

    seconds = 30
    association_window_s = 0.2
    max_recent = 12

    def __init__(self):
        self.events: deque[tuple[float, str]] = deque(maxlen=120)
        self.labels: deque[tuple[float, str]] = deque(maxlen=12)
        self._visuals: deque[_VisualEvent] = deque(maxlen=120)
        self._label_events: deque[_LabelEvent] = deque(maxlen=12)
        self.clear()

    def clear(self) -> None:
        self.events.clear()
        self.labels.clear()
        self._visuals.clear()
        self._label_events.clear()
        self._order: int = 0
        self.current_label: str | None = None
        self.app: str | None = None
        self.scope: tuple | None = None
        self.thumb: object = None
        self.last: float | None = None
        self.last_label: float | None = None

    def clock_reversed(self, now: float) -> bool:
        return (self.last is not None and now < self.last) or (self.last_label is not None and now < self.last_label)

    def expire(self, now: float) -> None:
        if self.last is not None and now - self.last >= self.seconds:
            self.clear()
            return
        while self.events and now - self.events[0][0] >= self.seconds:
            self.events.popleft()
        while self._visuals and now - self._visuals[0].at >= self.seconds:
            self._visuals.popleft()
        while self.labels and now - self.labels[0][0] >= self.seconds:
            self.labels.popleft()
        while self._label_events and now - self._label_events[0].at >= self.seconds:
            self._label_events.popleft()
        if not self.labels:
            self.current_label = None

    def observe_labels(self, scope: tuple, app: str, now: float, entries, *, frame_seq: int | None = None) -> None:
        """Classify visible text from the client's validated table for this shared app."""
        self.expire(now)
        if (
            self.scope not in (None, scope)
            or self.app not in (None, app)
            or (self.last_label is not None and now < self.last_label)
        ):
            self.clear()
        self.scope, self.app, self.last_label = scope, app, now
        size = (scope[1], scope[2]) if len(scope) >= 3 else None
        label, area, ambiguous = status_observation(entries, size)
        if label != self.current_label:
            if self.current_label is not None and self._label_events and self._label_events[-1].cleared_at is None:
                self._label_events[-1].cleared_at = now
            if label is not None:
                self._order += 1
                self.labels.append((now, label))
                self._label_events.append(_LabelEvent(now, label, area, ambiguous, _valid_seq(frame_seq), self._order))
        self.current_label = label

    def recent_labels(self, now: float) -> list[dict]:
        if self.clock_reversed(now):
            self.clear()
            return []
        self.expire(now)
        return [
            {"age_ms": round(1000 * (now - at)), "label": label}
            for at, label in self.labels
            if 0 <= now - at < self.seconds
        ]

    def observe(self, frame: Frame, thumb, box) -> None:
        self.expire(frame.t)
        if self.scope != view(frame) or (self.last is not None and frame.t < self.last):
            self.clear()
        if self.thumb is not None and box is not None:
            area = region((frame.width, frame.height), box)
            self._order += 1
            self.events.append((frame.t, area))
            self._visuals.append(_VisualEvent(frame.t, area, _valid_seq(getattr(frame, "seq", None)), self._order))
        self.scope = view(frame)
        self.thumb = thumb
        self.last = frame.t

    def recent(self, now: float) -> list[dict]:
        if self.clock_reversed(now):
            self.clear()
            return []
        self.expire(now)
        return [
            {"age_ms": round(1000 * (now - at)), "region": area}
            for at, area in list(self.events)[-self.max_recent :]
            if 0 <= now - at < self.seconds
        ]

    @staticmethod
    def _relevant(label_event: _LabelEvent, visual: _VisualEvent) -> bool:
        return (
            label_event.label == "conflicting_labels"
            or label_event.ambiguous_location
            or label_event.label_region is None
            or visual.region == "wide area"
            or visual.region == label_event.label_region
        )

    @staticmethod
    def _classify_association(
        label_event: _LabelEvent, candidates: list[_VisualEvent]
    ) -> tuple[str, str | None, list[_VisualEvent]]:
        if label_event.label == "conflicting_labels" or label_event.ambiguous_location:
            return "ambiguous", None, []
        if not candidates:
            return "unmatched", None, []
        regions = {v.region for v in candidates}
        if len(regions) > 1 or "wide area" in regions or label_event.label_region is None:
            return "ambiguous", None, []
        matched = next(iter(regions))
        if matched == label_event.label_region:
            return "matched", matched, candidates
        return "unmatched", None, []

    def recent_timeline(self, now: float) -> list[dict]:
        """Bounded chronological timeline relating transient UIA states to visual regions.

        Associations require the active scope, a fresh frame/time match, and a single
        localized region; ambiguous or broad changes abstain.
        """
        if self.clock_reversed(now):
            self.clear()
            return []
        self.expire(now)
        visuals = [v for v in self._visuals if 0 <= now - v.at < self.seconds]
        labels = [e for e in self._label_events if 0 <= now - e.at < self.seconds]
        if not visuals and not labels:
            return []

        visuals_by_seq: dict[int, list[_VisualEvent]] = {}
        for v in visuals:
            if v.seq is not None:
                visuals_by_seq.setdefault(v.seq, []).append(v)

        label_seq_counts: dict[int, int] = {}
        for e in labels:
            if e.seq is not None:
                label_seq_counts[e.seq] = label_seq_counts.get(e.seq, 0) + 1

        associations: dict[int, tuple[str, str | None]] = {}
        claimed_visual_orders: set[int] = set()
        exact_matched_seqs: set[int] = set()
        pending_labels: list[_LabelEvent] = []

        # Pass 1: exact frame_seq association when visual events exist on that frame.
        for e in labels:
            if e.seq is not None and e.seq in visuals_by_seq:
                exact_matched_seqs.add(e.seq)
                if label_seq_counts[e.seq] > 1:
                    associations[e.order] = ("ambiguous", None)
                    continue
                assoc, area, claimed = self._classify_association(e, visuals_by_seq[e.seq])
                associations[e.order] = (assoc, area)
                claimed_visual_orders.update(v.order for v in claimed)
            else:
                pending_labels.append(e)

        # Pass 2: tight time-window fallback when no visual diff landed on the exact frame_seq.
        window_candidates: dict[int, list[_VisualEvent]] = {}
        visual_claimants: dict[int, int] = {}
        for e in pending_labels:
            cands = [
                v
                for v in visuals
                if v.order not in claimed_visual_orders
                and (v.seq is None or v.seq not in exact_matched_seqs)
                and abs(v.at - e.at) <= self.association_window_s
                and self._relevant(e, v)
            ]
            window_candidates[e.order] = cands
            for v in cands:
                visual_claimants[v.order] = visual_claimants.get(v.order, 0) + 1

        for e in pending_labels:
            cands = window_candidates[e.order]
            if any(visual_claimants[v.order] > 1 for v in cands):
                associations[e.order] = ("ambiguous", None)
                continue
            assoc, area, claimed = self._classify_association(e, cands)
            associations[e.order] = (assoc, area)
            claimed_visual_orders.update(v.order for v in claimed)

        # Pass 3: assemble bounded chronological timeline (oldest first).
        items: list[tuple[float, int, dict]] = []
        for e in labels:
            assoc, area = associations[e.order]
            entry: dict = {
                "kind": "state_label",
                "age_ms": round(1000 * (now - e.at)),
                "label": e.label,
                "association": assoc,
                "still_visible": e.cleared_at is None and e.label == self.current_label and e is labels[-1],
                "verified": False,
            }
            if assoc == "matched" and area is not None:
                entry["region"] = area
            elif assoc == "unmatched" and e.label_region is not None:
                entry["label_region"] = e.label_region
            if e.cleared_at is not None and e.at <= e.cleared_at <= now:
                entry["cleared_age_ms"] = round(1000 * (now - e.cleared_at))
            items.append((e.at, e.order, entry))

        for v in visuals:
            if v.order in claimed_visual_orders:
                continue
            items.append(
                (
                    v.at,
                    v.order,
                    {
                        "kind": "visual_change",
                        "age_ms": round(1000 * (now - v.at)),
                        "region": v.region,
                        "verified": False,
                    },
                )
            )

        items.sort(key=lambda item: (item[0], item[1]))
        return [entry for _, _, entry in items[-self.max_recent :]]

    @staticmethod
    def uncertainty(timeline: list[dict]) -> list[str]:
        notes: list[str] = []
        if any(e["kind"] == "state_label" for e in timeline):
            notes.append("observed_labels_unverified")
        if any(e["kind"] == "visual_change" for e in timeline):
            notes.append("pixel_deltas_unlabelled")
        if any(e.get("label") == "conflicting_labels" for e in timeline):
            notes.append("conflicting_labels")
        if any(e.get("association") == "ambiguous" for e in timeline):
            notes.append("ambiguous_association")
        if any(e.get("association") == "unmatched" for e in timeline):
            notes.append("unmatched_label")
        return notes
