"""The Desks text worker must never treat a model reply as desktop commands."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
try:
    from freefall_pc.notes import propose
finally:
    sys.path.pop(0)


class Plan:
    def __init__(self, *chunks, account="chatgpt"):
        self.chunks = chunks
        self.account = {"type": account}
        self.sent = False

    async def _client(self):
        return self

    async def stream(self, messages):
        self.sent = True
        assert [m.role for m in messages] == ["system", "user"]
        assert messages[1].content == "Two open roles"
        for chunk in self.chunks:
            yield chunk


def test_notes_only_with_plan():
    provider = Plan(account="apiKey")
    assert asyncio.run(propose("Two open roles", provider)) is None
    assert not provider.sent


def test_one_complete_reviewable_table_only():
    table = '{"columns":["Role","Openings"],"rows":[{"cells":["Designer","2"]}]}'
    assert asyncio.run(propose("Two open roles", Plan(table))) == "Role\tOpenings\nDesigner\t2"
    for chunks in [(), ("click 100 100",), (table, "click 100 100"), (table[:-1],), (table, table)]:
        assert asyncio.run(propose("Two open roles", Plan(*chunks))) is None
