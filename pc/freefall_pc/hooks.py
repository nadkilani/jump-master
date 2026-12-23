"""The registry feature modules use. Every function returns what it was given,
so each works as a decorator:

    from freefall_pc import hooks

    hooks.request_field("timer", validate=check_timer)   # a request field
    @hooks.on_config                                    # fn(cfg, req) -> None or Config
    @hooks.on_op("pause")                               # fn(ctx, msg), sync or async
    @hooks.on_client_message("ax.elements")             # fn(ctx, event) -> see below
    @hooks.on_brain_message("computer.commands")
    @hooks.on_brain_media                               # fn(ctx, data) -> None or DROP
    @hooks.memory_lines                                 # fn(ctx) -> str, list of str or None
    @hooks.on_start                                     # fn(ctx), before the client starts
    @hooks.on_client_started                            # fn(ctx), while the client connects
    @hooks.on_end                                       # fn(ctx, outcome)
    @hooks.client_args                                  # fn(ctx) -> flags for the native client
    @hooks.client_options                               # fn(ctx) -> list of client flags

A message hook gets the decoded event (`{"type": ..., "data": {...}}`) and returns:
- None: pass it on unchanged (observe only);
- DROP (or []): drop it; keep it in ctx.state and send it later to hold it;
- a dict: send that event instead;
- a list of dicts: send these instead, in order (inject before or after).
Hooks run in registration order (module name order, then order in the module);
each later hook sees what the earlier ones returned. Binary frames are never
shown to message hooks; on_brain_media sees the brain's binary frames (13-byte
header `>BdI`: kind, ts, seq; then the payload) and may drop them. The first message of a connection (session.create) is not
hooked: it carries the owner proof.
"""
import importlib
import inspect
import pkgutil

DROP = object()

# Fields the desktop app sends today. A feature declares any other field with
# request_field(); anything else is refused (Registry.refuse_unknown).
CORE_FIELDS = frozenset({"vendor", "model", "key", "task", "context", "instructions", "desktop",
                         "mode", "app", "identity", "approved"})

# Control ops the worker handles itself (control.BUILTIN).
RESERVED_OPS = frozenset({"stop"})

# Flags a client_args hook may add to the native client's command line.
# `--live` keeps the client serving a Live session (features/live.py);
# `--desktop` shares the display that holds the front window (features/displays.py).
CLIENT_FLAGS = frozenset({"--marks", "--pace-slow", "--open", "--routines", "--live", "--desktop"})

# Lifecycle outcomes passed to on_end hooks.
OUTCOMES = ("done", "stopped", "error")

# Native client flags a feature may add with client_options, each taking one
# value. Nothing that widens what is shared or acted on is ever listed here.
# `--display N` and `--display-bounds X,Y,W,H` name the one whole display the
# person approved instead of display 1 (request.check_display, issue 23).
# `--desk ENDPOINT` binds the session to a browser of its own instead of an
# app on the person's screen (features/desk.py): it shares nothing of theirs.
OPTION_FLAGS = frozenset({"--exclude-app", "--exclude-site", "--display", "--display-bounds", "--desk"})


class Registry:
    def __init__(self):
        self.fields = {}          # name -> validate(value, req) or None
        self.config = []          # fn(cfg, req)
        self.ops = {}             # op -> fn(ctx, msg)
        self.client_messages = []  # (types or None, fn)
        self.brain_messages = []
        self.brain_media = []     # fn(ctx, data) for binary frames from the brain
        self.memory = []          # fn(ctx)
        self.start = []           # fn(ctx)
        self.client_started = []  # fn(ctx)
        self.end = []             # fn(ctx, outcome)
        self.client_args = []     # fn(ctx) -> list of CLIENT_FLAGS
        self.core = []            # fn(cfg, req): owns a guarded setting (on_core_config)
        self.queries = {}         # name -> fn(args) for `bridge.py --query` (settings_query)
        self.options = []         # fn(ctx) -> client flags (OPTION_FLAGS)

    def refuse_unknown(self, req):
        """Refuse fields nobody declared."""
        for name in req:
            if name not in CORE_FIELDS and name not in self.fields:
                raise ValueError("Unknown request field: " + str(name)[:40])

    def validate_fields(self, req):
        """Run the feature validators of the fields present."""
        for name, validate in self.fields.items():
            if name in req and validate is not None:
                validate(req[name], req)


_registry = Registry()
_loaded = set()


def registry():
    return _registry


def use(new):
    """Swap the registry (tests). Returns the previous one."""
    global _registry
    old, _registry = _registry, new
    return old


def request_field(name, validate=None):
    """Declare a request field. `validate(value, req)` raises ValueError to refuse the request."""
    if name in CORE_FIELDS or name in _registry.fields:
        raise ValueError("request field already declared: " + name)
    _registry.fields[name] = validate
    return validate


def on_config(fn):
    """`fn(cfg, req)` adjusts the brain Config after the core checks; it may return a new Config.
    Security settings (provider, dry run, confirmations and others in request.GUARDED) cannot be weakened."""
    _registry.config.append(fn)
    return fn


def on_op(op):
    """Handle the control line `{"op": op, ...}` from the UI with `fn(ctx, msg)`."""
    def register(fn):
        if op in RESERVED_OPS or op in _registry.ops:
            raise ValueError("control op already registered: " + op)
        _registry.ops[op] = fn
        return fn
    return register


def _message_hook(target, types):
    if callable(types):  # used bare: @on_client_message
        target.append((None, types))
        return types
    wanted = None if types is None else frozenset([types] if isinstance(types, str) else types)

    def register(fn):
        target.append((wanted, fn))
        return fn
    return register


def on_client_message(types=None):
    """Hook messages from the native client to the brain, optionally only these types."""
    return _message_hook(_registry.client_messages, types)


def on_brain_message(types=None):
    """Hook messages from the brain to the native client, optionally only these types."""
    return _message_hook(_registry.brain_messages, types)


def on_brain_media(fn):
    """`fn(ctx, data)` sees each binary frame from the brain to the client
    (header `>BdI` then the payload); returning DROP keeps it from the client."""
    _registry.brain_media.append(fn)
    return fn


def memory_lines(fn):
    """`fn(ctx)` returns extra lines for the brain's memory text (model providers only)."""
    _registry.memory.append(fn)
    return fn


def on_start(fn):
    """`fn(ctx)` runs once the request is accepted, before the native client starts."""
    _registry.start.append(fn)
    return fn


def client_options(fn):
    """`fn(ctx)` returns flags for the native client as a list of strings: flag,
    value pairs, flags from OPTION_FLAGS only. Anything else stops the task."""
    _registry.options.append(fn)
    return fn


def option_args(ctx):
    """The client flags every client_options hook asks for, checked (fail closed)."""
    args = []
    for fn in _registry.options:
        out = fn(ctx) or []
        if (not isinstance(out, list) or len(out) % 2 or
                not all(isinstance(x, str) and x and "\0" not in x for x in out)):
            raise ValueError("A feature asked for a client setting that could not be read.")
        for flag in out[0::2]:
            if flag not in OPTION_FLAGS:
                raise ValueError("A feature asked for a client setting that is not allowed.")
        args.extend(out)
    return args


def on_client_started(fn):
    """`fn(ctx)` runs right after the native client process started, while it
    connects: work done here overlaps the client's own start. Sync and short."""
    _registry.client_started.append(fn)
    return fn


def on_end(fn):
    """`fn(ctx, outcome)` runs when the task ends; outcome is "done", "stopped" or "error"."""
    _registry.end.append(fn)
    return fn


def client_args(fn):
    """`fn(ctx)` returns flags (from CLIENT_FLAGS) for the native client's command line."""
    _registry.client_args.append(fn)
    return fn


def extra_client_args(ctx):
    """The flags the client_args hooks ask for, once each. A flag outside
    CLIENT_FLAGS refuses the task: the client's arguments are not a free channel."""
    out = []
    for fn in _registry.client_args:
        for flag in fn(ctx) or []:
            if flag not in CLIENT_FLAGS:
                raise ValueError("A feature asked for an unknown client option.")
            if flag not in out:
                out.append(flag)
    return out


def on_core_config(fn):
    """`fn(cfg, req)` sets a guarded setting this feature owns and validates itself
    (the decision model), as part of the core checks, before the guarded settings
    are fixed. It may return a new Config. It must fail closed: raise ValueError to
    refuse the request. Not for anything an on_config hook can do."""
    _registry.core.append(fn)
    return fn


def settings_query(name):
    """`fn(args)` answers `bridge.py --query <name> [args]` for the settings page
    (a model list, a sign-in check) with one JSON object. No task, no request and no
    key: the worker environment is scrubbed first."""
    def register(fn):
        if name in _registry.queries:
            raise ValueError("settings query already registered: " + name)
        _registry.queries[name] = fn
        return fn
    return register


async def call(fn, *args):
    """Call a sync or async hook."""
    result = fn(*args)
    if inspect.isawaitable(result):
        result = await result
    return result


def load_features(package="freefall_pc.features"):
    """Import every module of `package` once, in sorted name order. A feature that
    fails to import stops the worker (fail closed): it may be a safety feature."""
    if package in _loaded:
        return
    pkg = importlib.import_module(package)
    names = sorted(m.name for m in pkgutil.iter_modules(pkg.__path__) if not m.name.startswith("_"))
    for name in names:
        importlib.import_module(package + "." + name)
    _loaded.add(package)
