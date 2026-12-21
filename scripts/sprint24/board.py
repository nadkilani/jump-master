"""One-shot shadow ranking across independently revocable observations.

One trusted owner serializes calls. Tickets stay with the originating
future. No renderer input, user authority or desktop action lives here.
"""

from dataclasses import dataclass

from .interrupt import Watch


@dataclass(frozen=True)
class Rank:
    byte: bool
    eta: float
    utility: float

    def __post_init__(self):
        # An unavailable ETA sorts last, still allowing stable ties.
        if type(self.byte) is not bool or not self.eta >= 0 or not 0 <= self.utility <= 1:
            raise ValueError("invalid shadow rank")


class Board:
    """Keep only job-local scores. Recompute both source and winner at the final cut."""

    def __init__(self):
        self._watches = [Watch() for _ in range(4)]
        self._ranks = [None] * 4
        self._byte = [None] * 4
        self._closed = False

    def _at(self, index):
        if type(index) is not int or not 0 <= index < len(self._watches):
            raise ValueError("unknown watch")
        return self._watches[index]

    def submit(self, index, byte):
        watch = self._at(index)
        if self._closed or watch.pending is not None or self._ranks[index] is not None:
            return None
        if type(byte) is not bool:
            raise ValueError("missing sensor binding")
        ticket = watch.submit()
        if ticket is not None:
            self._byte[index] = byte
        return ticket

    def accept(self, index, ticket, rank):
        watch = self._at(index)
        if (
            self._closed
            or not isinstance(rank, Rank)
            or rank.byte is not self._byte[index]
            or not watch.consume(ticket)
        ):
            return False
        self._ranks[index] = rank
        return True

    def hold(self, index):
        watch = self._at(index)
        self._ranks[index] = self._byte[index] = None
        return watch.onset()

    def resolve(self, index, turn, verdict):
        """A job may finish separately. A stop ends the entire board."""
        watch = self._at(index)
        if verdict in ("stop", "takeover", "disconnect"):
            self.stop()
        elif verdict == "finished":
            if watch.held and watch.turn is turn:
                watch.resolve(turn, "stop")
        else:
            watch.resolve(turn, verdict)

    def stop(self):
        self._closed = True
        self._ranks = [None] * 4

    def take(self):
        """Inert log only. A held or unresolved watch blocks publishing any choice."""
        if self._closed:
            return None
        live = [i for i, w in enumerate(self._watches) if not w.closed]
        if not live or any(self._ranks[i] is None for i in live):
            return None
        fastest = min(live, key=lambda i: self._ranks[i].eta)
        sensor = self._ranks[fastest].byte
        candidates = (i for i in live if self._ranks[i].byte == sensor)
        winner = max(candidates, key=lambda i: self._ranks[i].utility)
        self.stop()
        return winner
