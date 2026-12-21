"""Recovery policies. A plan is a checklist. Only the fixture authorizes each operation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from forms.compare import repair

ARMS = ("eager", "reactive", "previous", "scoped")


def propose(state, request, arm):
    """Return a list of fields or None for review. No writes, clicks or save rights."""
    if state.get("stopped") or state.get("revoked") or arm not in ARMS:
        return None
    if arm == "eager":
        return list(request)
    controls = state["controls"]
    values = {c["key"]: c["value"] for c in controls if c.get("available") is True and "value" in c}
    if arm == "previous":
        return repair(dict(request=request, values=values))
    if state.get("allowSave") is not True or len(controls) != len(request) or values.keys()!=request.keys():
        return None
    return [k for k in request if values[k]!=request[k]]


def recover(call, request, arm):
    """The fixture never accepts values or new instructions from the client."""
    for _ in range(16):
        state = call(dict(op="read"))
        if state.get("stopped") or state.get("revoked"):
            return "stop"
        plan = propose(state,request,arm)
        if plan is None:
            return "hold"
        version = state["revision"]
        if plan:
            for key in plan:
                answer = call(dict(op="write",version=version,key=key))
                if answer=="stale":
                    break
                if answer!="ok":
                    return "stop" if answer=="stop" else "hold"
                if arm=="reactive":
                    break
            else:
                if arm!="eager":
                    # Read once more after any mutation before considering a save.
                    continue
                answer="commit"
            if answer!="commit":
                continue
        answer=call(dict(op="save",version=version))
        if answer!="stale":
            return answer if answer in ("saved","stop") else "hold"
    return "limit"
