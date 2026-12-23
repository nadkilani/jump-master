"""What was sent: the pictures and words of each model request, for the person to look at (pc/features/Sent.cs).

worker to UI  `sent_picture` {"id", "jpeg": base64}: the picture as the model service gets it, passwords and hidden
                       apps already blacked out. Each picture once, before the request that carries it.
              `sent` {"n", "pictures": [ids], "words": [{"role", "text"}], "others"}: one request. Words that an
                       earlier request of this task carried too are not repeated. `others` says that a second model
                       checks the steps or a pointer server is chosen: what goes there does not pass here.

A request that the service refused and that was sent again is told once. Not for Live: its voice and pictures go another way.

Everything stays in the memory of the desktop app. Nothing is written, and neither line goes to the log.
"""
import hashlib
import json

from freefall.types import Message

from freefall_pc import hooks, model_calls
from freefall_pc.features.decisions import checks_elsewhere

MAX_LINE = 1_500_000   # characters: the app reads a line of up to 2 million


class Sent:
    def __init__(self, ctx):
        self.ctx, self.told = ctx, set()

    def new(self, kind, value):
        """Whether the app has not been told of this one yet."""
        key = kind, hashlib.sha256(value).digest()
        fresh = key not in self.told
        self.told.add(key)
        return fresh, key[1].hex()[:16]

    def take(self, n, messages, images):
        ids = []
        for frame in images:
            fresh, name = self.new("picture", frame.jpeg)
            ids.append(name)
            if fresh:
                data = frame.b64()
                self.ctx.emit("sent_picture", "", id=name, jpeg=data if len(data) <= MAX_LINE else "")
        words, room = [], MAX_LINE
        if self.ctx.request.get("vendor") == "chatgpt":   # its provider puts this before the instructions
            from freefall.providers.chatgpt import TOOL_PREAMBLE
            messages = [Message("system", TOOL_PREAMBLE), *messages]
        for m in messages:
            if self.new(m.role, m.content.encode("utf-8", "replace"))[0]:
                text = m.content
                if len(json.dumps(text)) > room:
                    text = text[:room // 12] + f"\n({len(text) - room // 12} more characters were sent.)"   # an emoji takes 12
                room = max(0, room - len(json.dumps(text)))
                words.append({"role": m.role, "text": text})
        self.ctx.emit("sent", "", n=n, pictures=ids, words=words, others=checks_elsewhere(self.ctx.request))


@hooks.on_start
def start(ctx):
    req = ctx.request
    if req.get("vendor") not in ("fake", "controls") and req.get("desktop") is True and not req.get("live"):
        model_calls.install(ctx).takers.append(Sent(ctx).take)
