"""Non-executing factorial probe. No changed prompt reaches a browser."""

import asyncio
import json
from pathlib import Path
import sys
from freefall.commands import parse_line
from freefall.decide.local import LocalDecider
from freefall.safety.gate import SafetyGate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from references import load


async def main(site):
    gate = SafetyGate(LocalDecider(), live=True)
    runs = load("standalone", site)["runs"]["sky"]["typed"]
    for task in ("enter-text", "enter-text-2"):
        prompt = runs[task]["result"]["reference"]
        name = prompt.split('"')[1]
        if "lower case" in prompt:
            name = name.lower()
        for variant, context in (("original", prompt), ("control", prompt.replace("Submit", "Next"))):
            for field in (False, True):
                target = [{"role": "field", "id": "tt"}] if field else []
                for line in ("click 100 100", f'type "{name}"'):
                    command = parse_line(line)
                    v = await gate.assess(command, context=f"Task: {context}\nRecent: ", targets=target)
                    print(
                        json.dumps(
                            dict(
                                task=task,
                                variant=variant,
                                field=field,
                                verb=command.verb,
                                decision=v.action,
                                reason=v.reason,
                                score=v.risk,
                            )
                        )
                    )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
