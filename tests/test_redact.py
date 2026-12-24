"""Provider failures that echo a credential never show it.

Every key here is synthetic. Bodies mimic gateways that echo the request back:
JSON messages, plain-text bodies, query strings and auth headers.
"""

import asyncio
import json
import re
import time

import httpx
import pytest

from freefall.config import Config
from freefall.providers import _http, get_provider
from freefall.providers.base import Message, ProviderError
from freefall.redact import MARK, MAX_SCAN, redact, redact_document
from freefall.types import Frame

OR_KEY = "sk-or-v1-" + "0a" * 16  # synthetic keys, built at runtime
ODD_KEY = "zz9plural-z-alpha-synthetic-777"  # no known shape: only caught as a configured value
GOOGLE_KEY = "AIza" + "S" * 35


def test_dotted_google_token_in_provider_text(keys):
    from freefall.redact import redact_provider_text

    token = "AQ." + "fake-_0123" * 5
    message = f"HTTP 400: rejected ({token}). Try again."
    expected = f"HTTP 400: rejected ({MARK}). Try again."
    assert redact(message) == expected
    assert redact_provider_text(message) == expected
    assert redact("AQ. short reference AQ.123") == "AQ. short reference AQ.123"


@pytest.fixture
def keys(monkeypatch):
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", ODD_KEY)


@pytest.fixture
def mock(monkeypatch):
    def install(handler):
        c = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(_http, "client", lambda base_url="": c)

    return install


def fail_with(provider):
    async def go():
        return [c async for c in provider.stream([Message("user", "hi")], images=(Frame(b"j", 4, 2, 0.0),))]

    with pytest.raises(ProviderError) as e:
        asyncio.run(go())
    return str(e.value)


def test_json_message_echoing_the_key_is_scrubbed(keys, mock):
    body = {"error": {"message": f"Invalid API key: {OR_KEY}", "code": 401}, "user_id": "u_123"}
    mock(lambda r: httpx.Response(401, json=body))
    msg = fail_with(get_provider("openrouter:x/y", Config()))
    assert OR_KEY not in msg and "sk-or" not in msg and "u_123" not in msg
    assert "HTTP 401" in msg and "Invalid API key" in msg and MARK in msg


def test_plain_text_body_echoing_headers_and_query_is_scrubbed(keys, mock):
    body = (
        f"502 Bad Gateway\nGET /v1/chat?key={GOOGLE_KEY}&alt=sse\n"
        f"Authorization: Bearer {OR_KEY}\nx-api-key: {ODD_KEY}\n"
    )
    mock(lambda r: httpx.Response(502, content=body.encode(), headers={"content-type": "text/plain"}))
    msg = fail_with(get_provider("openrouter:x/y", Config()))
    for secret in (OR_KEY, ODD_KEY, GOOGLE_KEY):
        assert secret not in msg
    assert "HTTP 502" in msg and "502 Bad Gateway" in msg and "alt=sse" in msg
    assert "Bearer [redacted]" in msg and "key=[redacted]" in msg


def test_configured_value_without_a_known_shape_is_scrubbed(keys, mock):
    mock(lambda r: httpx.Response(400, json={"error": {"message": f"bad token {ODD_KEY}", "type": "auth_error"}}))
    msg = fail_with(get_provider("openrouter:x/y", Config()))
    assert ODD_KEY not in msg and "bad token" in msg


def test_key_at_the_cut_off_is_not_left_half_visible(keys):
    body = json.dumps({"error": {"message": "x" * 380 + OR_KEY}}).encode()
    text = _http._safe_error_text(body)
    assert len(text) <= 400 and "sk-or" not in text and OR_KEY[:12] not in text


def test_stream_error_event_is_scrubbed(keys, mock):
    events = f"data: {json.dumps({'error': {'message': 'upstream said ' + OR_KEY}})}\n\n"
    mock(lambda r: httpx.Response(200, content=events.encode(), headers={"content-type": "text/event-stream"}))
    msg = fail_with(get_provider("openrouter:x/y", Config()))
    assert OR_KEY not in msg and "upstream said" in msg


def test_error_codes_survive(keys):
    assert (
        _http._safe_error_text(json.dumps({"error": {"message": "quota", "code": "rate_limited"}}).encode())
        == "quota (rate_limited)"
    )
    assert (
        _http._safe_error_text(b'[{"error": {"message": "model not found", "status": "NOT_FOUND"}}]')
        == "model not found (NOT_FOUND)"
    )


def test_redact_shapes_and_custom_key_env(monkeypatch):
    monkeypatch.setenv("MY_CLAUDE", "plain-value-without-shape-42")
    cfg = Config()
    cfg.set_key_env("anthropic", "MY_CLAUDE")  # --key-env anthropic=MY_CLAUDE
    body = {"api_key": "ab" * 6, "note": "plain-value-without-shape-42 " + "sk-ant-api03-" + "a" * 8}
    out = redact(json.dumps(body))
    assert "ab" * 6 not in out and "plain-value-without-shape-42" not in out and "sk-ant" not in out
    assert '"note"' in out
    # ordinary words and short values stay
    assert redact("model not found (404), retry later") == "model not found (404), retry later"
    assert redact("Bearer") == "Bearer"


def test_provider_error_scrubs_its_own_message(keys):
    assert OR_KEY not in str(ProviderError(f"boom {OR_KEY}"))


@pytest.mark.parametrize("scheme", ["ApiKey", "Token", "OAuth", "Digest"])
def test_authorization_other_schemes_scrub_the_token_not_the_scheme(scheme):
    # Compat gateways echo headers back with schemes other than Bearer/Basic.
    # The scrubber must not eat the scheme word and leave the token plain.
    token = "abcdef" + "1234567890" + "secret"  # synthetic, built at runtime
    out = redact(f"upstream said Authorization: {scheme} {token} (401)")
    assert token not in out
    assert f"{scheme} {MARK}" in out


def test_jwt_is_scrubbed():
    # Synthetic three-segment shape, assembled at runtime (like the keys above)
    # so no literal token-shaped string sits in the source for secret scanners.
    jwt = ".".join(
        [
            "eyJ" + "hbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
            "eyJ" + "zdWIiOiJ0ZXN0LXN1YmplY3QifQ",
            "dGVzdHNpZ25hdHVyZWR1bW15",
        ]
    )
    out = redact(f"token rejected: {jwt} retry later")
    assert jwt not in out
    assert "token rejected:" in out and "retry later" in out


def test_longest_extra_secret_wins_over_its_prefix():
    long = "secret" + "1234567890"  # synthetic, built at runtime
    out = redact(f"a {long} b", extra=[long[:9], long])
    assert long not in out
    assert "4567890" not in out
    assert out == f"a {MARK} b"


@pytest.mark.parametrize("scheme", ["CustomScheme", "Foo", "x"])
def test_unknown_authorization_scheme_never_leaves_its_token(scheme):
    # A scheme the scrubber does not know cannot be told apart from the token,
    # so nothing of the value may survive (a long scheme used to be eaten
    # itself, leaving the token plain).
    token = "abcdef" + "1234567890" + "secret"  # synthetic, built at runtime
    out = redact(f"upstream said Authorization: {scheme} {token} (401)")
    assert token not in out
    assert MARK in out


FAKE_PASS = "-".join(["synthetic", "proxy", "pass"])  # built at runtime, not a literal credential


@pytest.mark.parametrize(
    "text, kept",
    [
        (f"InvalidProxy: socks5h://user:ab/{FAKE_PASS}@127.0.0.1:9", "socks5h://[redacted]@127.0.0.1:9"),
        (
            f"cannot connect to http://u:p@ss/{FAKE_PASS}@proxy.example:3128 now",
            "http://[redacted]@proxy.example:3128 now",
        ),
        ("https://api.example/v1/models is fine", "https://api.example/v1/models is fine"),
    ],
)
def test_url_credentials_are_scrubbed_whatever_the_password_holds(text, kept):
    out = redact(text)
    assert kept in out and FAKE_PASS not in out


def test_proxy_passwords_in_use_are_scrubbed_anywhere(monkeypatch):
    # A password from the proxy setting is hidden even outside a URL, raw or
    # percent-decoded; nothing needs to pass it in as extra.
    # Built at runtime from parts, so no literal looks like a credential.
    head, tail = "synthetic", "proxy-pass"
    raw, encoded = f"{head}/{tail}", f"{head}%2F{tail}"
    monkeypatch.setenv("SOCKS_PROXY", "socks5://user:" + encoded + "@127.0.0.1:9")
    out = redact(f"auth failed: {raw} and {encoded}")
    assert tail not in out and out.count(MARK) == 2


@pytest.mark.parametrize("unit", ["http://a/", "://", "a@", "http://u:p@h/"])
def test_redact_stays_fast_on_long_text_without_spaces(unit):
    # A provider can return a huge error body; the URL scrub must stay linear.
    import time

    text = unit * (200_000 // len(unit))
    start = time.perf_counter()
    out = redact(text)
    assert time.perf_counter() - start < 0.2
    assert len(out) <= len(text)


def test_redact_scans_only_the_first_64_kb():
    from freefall.redact import MAX_SCAN

    out = redact("x" * MAX_SCAN + "tail")
    assert len(out) == MAX_SCAN and "tail" not in out


@pytest.mark.parametrize(
    "text",
    [
        "password=correcthorsebatterystaple",
        '{"password": "correcthorsebatterystaple"}',
        "?password=correcthorsebatterystaple&user=ana",
        '{"client_secret": "correcthorsebatterystaple"}',
        "refresh_token=correcthorsebatterystaple",
        "Account password: correcthorsebatterystaple",
    ],
)
def test_a_password_made_of_words_is_scrubbed_by_its_label(text):
    # A password is often words, so the random-run heuristic cannot catch it and
    # a configured value only helps when it is this process's own key. The label
    # is what makes it a credential.
    out = redact(text)
    assert "correcthorsebatterystaple" not in out
    assert MARK in out


def test_a_word_shaped_password_reaches_no_provider_error():
    from freefall.redact import redact_provider_text

    out = redact_provider_text('{"error": {"message": "bad password=correcthorsebatterystaple"}}')
    assert "correcthorsebatterystaple" not in out


def test_a_password_label_alone_does_not_scrub_the_text_after_it():
    # "password is too short" is prose: only a label with a value after ":" or
    # "=" is a credential.
    text = "the password is too short"
    assert redact(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "X-Auth-Token: correcthorsebatterystaple",
        "Private-Token: correcthorsebatterystaple",
        "auth_token=correcthorsebatterystaple",
        '{"secret_key": "correcthorsebatterystaple"}',
        '{"private_key": "correcthorsebatterystaple"}',
        "AWS_SECRET_ACCESS_KEY=correcthorsebatterystaple",
        "AWS_SESSION_TOKEN=correcthorsebatterystaple",
        "Cookie: session=correcthorsebatterystaple; theme=dark",
        "Set-Cookie: sid=correcthorsebatterystaple; HttpOnly",
    ],
)
def test_every_labelled_credential_is_scrubbed_by_its_label(text):
    out = redact(text)
    assert "correcthorsebatterystaple" not in out
    assert MARK in out


def test_a_cookie_header_keeps_the_header_name():
    out = redact("Cookie: session=correcthorsebatterystaple")
    assert out.startswith("Cookie: [redacted]")


def test_a_short_cookie_value_is_left_alone():
    # Nothing to hide, and the line stays readable.
    text = "cookie: none"
    assert redact(text) == text


def test_bearer_and_basic_with_colons_are_fully_scrubbed():
    # Gateway tokens formatted as id:secret or Basic user:pass must not leak
    # the suffix (or the whole token when the prefix before ':' is short).
    short_prefix = "v1" + ":" + "super" + "secret999"
    out = redact(f"Authorization: Bearer {short_prefix} (401)")
    assert short_prefix not in out and "secret999" not in out
    assert f"Bearer {MARK} (401)" in out

    long_prefix = "key12345" + ":" + "tail" + "secret999"
    out = redact(f"Authorization: Bearer {long_prefix}")
    assert "tail" not in out and "secret999" not in out
    assert out == f"Authorization: Bearer {MARK}"

    basic_pair = "alice" + ":" + "pass" + "word999"
    out = redact(f"Authorization: Basic {basic_pair}")
    assert "pass" not in out and "word999" not in out
    assert out == f"Authorization: Basic {MARK}"


def test_single_quoted_python_dict_headers_are_scrubbed():
    # Python repr() of dicts/httpx headers uses single quotes.
    sec = "abc" + "def" + "1234567890"
    api_hdr = redact(f"{{'x-api-key': '{sec}', 'host': 'api.example.com'}}")
    assert sec not in api_hdr
    assert f"'x-api-key': '{MARK}'" in api_hdr and "'host': 'api.example.com'" in api_hdr

    tok_hdr = redact(f"{{'Authorization': 'Token {sec}', 'host': 'api.example.com'}}")
    assert sec not in tok_hdr
    assert f"'Authorization': 'Token {MARK}'" in tok_hdr and "'host': 'api.example.com'" in tok_hdr

    json_tok = redact(json.dumps({"Authorization": f"Token {sec}", "host": "api.example.com"}))
    assert sec not in json_tok
    # The fork's older unknown-scheme rule also scrubs the space after the colon.
    assert f'"Token {MARK}"' in json_tok

    custom_hdr = redact(f"{{'Authorization': 'CustomScheme {sec}', 'host': 'api.example.com'}}")
    assert sec not in custom_hdr
    assert MARK in custom_hdr and "'host': 'api.example.com'" in custom_hdr


def test_url_fragment_secrets_are_scrubbed_and_hash_ends_query_secret():
    sec = "frag" + "token" + "987654"
    frag_key = redact(f"https://example.com/cb#key={sec}&state=ok")
    assert sec not in frag_key
    assert f"#key={MARK}&state=ok" in frag_key

    frag_out = redact(f"https://example.com/cb#access_token={sec}&state=ok")
    assert sec not in frag_out
    assert f"#access_token={MARK}&state=ok" in frag_out

    query_out = redact(f"https://example.com/v1?key={sec}#section")
    assert sec not in query_out and f"?key={MARK}" in query_out


def test_parenthesis_inside_tokens_is_not_truncated():
    tail = "SEC" + "RET" + "987654"
    assert redact(f"x-api-key: ab){tail}") == f"x-api-key: {MARK}"
    assert redact(f"Bearer abc){tail}") == f"Bearer {MARK}"
    assert redact(f"Basic ab){tail}") == f"Basic {MARK}"
    assert redact(f"Authorization: Bearer abc){tail}") == f"Authorization: Bearer {MARK}"
    assert redact(f"Authorization: Token ab){tail}") == f"Authorization: Token {MARK}"


def test_ordinary_text_after_bearer_and_basic_is_not_over_redacted():
    for benign in (
        "Basic usage: run",
        "Bearer 12:30:45",
        "Basic 09:15:00",
        "Bearer 12:30:45Z",
        "Bearer error: 401",
        "Bearer token: missing",
        "Basic https://example.com/docs",
    ):
        assert redact(benign) == benign

    sec = "sec" + "ret" + "999111"
    assert redact(f"Bearer 12:30:45:{sec}") == f"Bearer {MARK}"
    assert redact(f"Bearer {sec}: token expired") == f"Bearer {MARK}: token expired"


def test_leading_space_inside_quoted_headers_is_scrubbed():
    sec = "abc" + "def" + "1234567890"
    json_tok = redact(json.dumps({"Authorization": f" Token {sec}", "host": "api.example.com"}))
    assert sec not in json_tok
    assert f'" Token {MARK}"' in json_tok and '"host": "api.example.com"' in json_tok

    py_tok = redact(f"{{'Authorization': ' Token {sec}', 'host': 'api.example.com'}}")
    assert sec not in py_tok
    assert f"'Authorization': ' Token {MARK}'" in py_tok

    custom = redact(json.dumps({"Authorization": f" CustomScheme {sec}", "host": "api.example.com"}))
    assert sec not in custom
    assert MARK in custom and '"host": "api.example.com"' in custom

    api_key = redact(json.dumps({"x-api-key": f" {sec}", "host": "api.example.com"}))
    assert sec not in api_key
    assert f'"x-api-key": " {MARK}"' in api_key

    truncated = redact(f'{{"x-api-key": "{sec}')
    assert sec not in truncated and MARK in truncated


def test_header_tuple_lists_are_scrubbed():
    sec = "tup" + "sec" + "1234567890"
    pairs = repr(
        [
            ("x-api-key", sec),
            ("Authorization", f"Token {sec}"),
            ("host", "api.example.com"),
        ]
    )
    out = redact(pairs)
    assert sec not in out
    assert f"('x-api-key', '{MARK}')" in out
    assert f"('Authorization', 'Token {MARK}')" in out
    assert "('host', 'api.example.com')" in out

    spaced_and_custom = repr(
        [
            ("Authorization", f" Token {sec}"),
            ("Authorization", f"CustomScheme {sec}"),
            ("x-api-key", f"ab){sec}"),
            ("Authorization", f"Bearer ab,{sec}"),
        ]
    )
    out2 = redact(spaced_and_custom)
    assert sec not in out2
    assert f"('Authorization', ' Token {MARK}')" in out2
    assert f"('Authorization', 'Bearer {MARK}')" in out2

    raw_bytes = repr(
        [
            (b"x-api-key", sec.encode()),
            (b"authorization", f"Token {sec}".encode()),
            (b"host", b"api.example.com"),
        ]
    )
    out3 = redact(raw_bytes)
    assert sec not in out3
    assert f"(b'x-api-key', b'{MARK}')" in out3
    assert f"(b'authorization', b'Token {MARK}')" in out3
    assert "(b'host', b'api.example.com')" in out3

    double_quoted = f'[("x-api-key", "{sec}"), ("Authorization", "Token {sec}")]'
    out4 = redact(double_quoted)
    assert sec not in out4
    assert f'("x-api-key", "{MARK}")' in out4 and f'("Authorization", "Token {MARK}")' in out4

    assert redact("['x-api-key', 'content-type', 'authorization']") == "['x-api-key', 'content-type', 'authorization']"
    assert redact("('x-api-key', 'content-type', 'authorization')") == "('x-api-key', 'content-type', 'authorization')"


def test_non_url_secret_and_token_assignments_with_hash_are_scrubbed():
    tail = "SEC" + "RET" + "456789"
    assert redact(f"secret=ab#{tail}") == f"secret={MARK}"
    assert redact(f"config: secret=ab#{tail} mode=fast") == f"config: secret={MARK} mode=fast"
    assert redact(f"token=ab#{tail}") == f"token={MARK}"
    assert redact(f"api_key=ab#{tail}") == f"api_key={MARK}"

    for url in (f"https://example.com/v1?secret={tail}#section", f"https://example.com/v1?api_key={tail}#section"):
        assert tail not in redact(url) and MARK in redact(url)

    assert redact("error: invalid token: expired") == "error: invalid token: expired"
    assert redact("not a secret: please retry") == "not a secret: please retry"
    assert redact('OSEvent("key_down", key="Backspace")') == 'OSEvent("key_down", key="Backspace")'

def test_quoted_and_tuple_patterns_stay_fast_on_long_text():
    import time

    for unit in ("authorization: '", "('x-api-key', '", "Bearer a:", "secret='a", "'authorization', '"):
        text = unit * (MAX_SCAN // len(unit))
        t0 = time.perf_counter()
        redact(text)
        assert time.perf_counter() - t0 < 2.0, unit


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_" + "A" * 36,  # GitHub classic PAT
        "github_pat_" + "A" * 22 + "_" + "B" * 59,  # GitHub fine-grained PAT
        "GOCSPX-" + "A" * 28,  # Google OAuth client secret
        "AKIA" + "A" * 16,  # AWS access key id
        "glpat-" + "A" * 20,  # GitLab PAT
        "npm_" + "A" * 36,  # npm token
        "pypi-" + "A" * 50,  # PyPI token
        "dckr_pat_" + "A" * 27,  # Docker Hub token
    ],
)
def test_distinctive_credential_shapes_are_scrubbed(secret):
    # Synthetic shapes, assembled at runtime, so no literal token-shaped string
    # sits in the source for secret scanners.
    out = redact(f"upstream said bad credential {secret} (401)")
    assert secret not in out
    assert "upstream said bad credential" in out and "(401)" in out
    assert MARK in out


def test_words_that_start_like_token_prefixes_stay():
    for text in ("ghp_short and npm_install", "AKIAB is not a key", "pypi-index docs", "the github_pat_ prefix"):
        assert redact(text) == text


# A PEM private key block, assembled from parts so no literal in the tree looks
# like a credential. A Google service-account JSON and an SSH key both carry
# one, and a gateway that echoes the request body puts the whole block in an
# error message that the brain then shows and writes to runs/*.jsonl.
BODY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSj"


def _pem(kind: str = "PRIVATE KEY", body: tuple[str, ...] = (BODY,), close: bool = True) -> str:
    head, tail = "-----BEGIN ", "-----"
    lines = [head + kind + tail, *body]
    if close:
        lines.append("-----END " + kind + tail)
    return "\n".join(lines)


@pytest.mark.parametrize(
    "kind",
    [
        "PRIVATE KEY",
        "RSA PRIVATE KEY",
        "EC PRIVATE KEY",
        "OPENSSH PRIVATE KEY",
        "ENCRYPTED PRIVATE KEY",
        "PGP PRIVATE KEY BLOCK",
    ],
)
def test_pem_private_key_block_is_scrubbed(kind):
    # Every PEM kind a key can arrive in, whole block gone, the message kept.
    block = _pem(kind)
    out = redact(f"provider rejected the request: {block} (status 401)")
    assert "BEGIN" not in out and BODY not in out
    assert MARK in out and out.startswith("provider rejected the request:") and "(status 401)" in out


def test_pem_block_without_its_footer_is_scrubbed_to_the_end():
    # A truncated error body: a half-key is still a key, so fail closed.
    block = _pem("PRIVATE KEY", close=False)
    out = redact(f"bad key: {block}\nMOREBODY")
    assert BODY not in out and "MOREBODY" not in out
    assert out.startswith("bad key: " + MARK)


def test_pem_block_inside_json_with_escaped_newlines_is_scrubbed():
    # A service-account JSON echoed back as a string keeps its newlines escaped.
    block = _pem().replace("\n", "\\n")
    out = redact(json.dumps({"error": "invalid_grant", "key": block}))
    assert BODY not in out
    assert "invalid_grant" in out


def test_private_key_words_without_a_block_are_left_alone():
    # Ordinary prose and a public key must not be eaten: only a BEGIN/END block
    # is a private key, and a public key is not a secret.
    for text in (
        "PRIVATE KEY is not a phrase we use",
        "the private key file is missing",
        "-----BEGIN PUBLIC KEY-----\nMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A\n-----END PUBLIC KEY-----",
    ):
        assert redact(text) == text


@pytest.mark.parametrize("text", [
    "Authorization: 045123  Date 2026-03-14  Total 312.40 EUR",
    "Payment authorization:\nTotal 312.40 EUR paid 2026-03-14",
    "Authorization: | 045123 | Total | 312.40 EUR",
    "TOTAL**************312.40 EUR",
    "Basic Accounting course syllabus",
    "Letter of Authorization: medical care of a child, 14 March 2026",
    "Cookie: chocolate chip recipe",
    "Password | User",
])
def test_a_document_keeps_its_dates_amounts_and_titles(text):
    assert redact_document(text) == text


@pytest.mark.parametrize("text", [
    "Authorization: Bearer S3ntinelA1b2C3d4E5f6",
    "Authorization: Basic S3ntinelA1b2C3d4E5f6==",
    "Password: S3ntinel",
    "Password: | S3ntinel | note",
    "API key | S3ntinel",
    "Passwort: S3ntinel",
    "the key sk-S3ntinelA1b2C3d4",
    "https://ana:S3ntinel@example.com/x",
    "-----BEGIN PRIVATE KEY-----\nS3ntinel\n-----END PRIVATE KEY-----",
])
def test_a_document_keeps_no_key_or_labelled_password(text):
    assert "S3ntinel" not in redact_document(text)


@pytest.mark.parametrize("text", [
    "Authorization: Basic YWxpY2U6",
    "Authorization: Basic alice:tulip-raven",
    "Proxy-Authorization: Token tulip-raven-77",
    "Authorization | Basic YWxpY2U6dHVsaXA= | note",
    "Cookie: session=tulipraven; theme=dark",
    "Cookie: theme=dark; sid=tulip raven",
    "Set-Cookie: sid=tulipraven; Expires=Wed, 21 Oct 2026 07:28:00 GMT; HttpOnly",
    "Cookie | sid=tulipraven | note",
    '"Authorization": "Bearer tulip-raven-77"',
    '{"Authorization": "Bearer tulipraven", "Accept": "json"}',
    '"Authorization": "Basic YWxpY2U6dHVsaXA="',
    "('Authorization', 'Bearer tulip-raven-77')",
    '{\\"Authorization\\": \\"Bearer tulip-raven-77\\"}',
    "\u201cAuthorization\u201d: \u201cBearer tulipraven\u201d",
    'curl -H "Authorization: Bearer tulipraven" https://example.com',
    "Authorization: Bearer tulipraven",
    "Authorization: Bearer tulip-raven-77 and more",
    '"Cookie": "sid=tulipraven; theme=raven dark"',
    "{'Cookie': 'sid=tulipraven'}",
    '{\\"Cookie\\": \\"sid=tulipraven\\"}',
    "\u201cCookie\u201d: \u201csid=tulipraven\u201d",
    'curl -b "sid=tulipraven; theme=raven" https://example.com',
    "curl https://example.com --cookie 'sid=tulipraven'",
    "curl -b sid=tulipraven https://example.com",
])
def test_a_document_keeps_no_header_that_signs_in(text):
    after = redact_document(text)
    assert MARK in after and not re.search("tulip|raven|YWxp", after) and after.endswith("| note") is text.endswith("| note")


@pytest.mark.parametrize("text", [
    "Authorization: Basic medical care of a child, 14 March 2026",
    "Authorization: Token payment, 312.40 EUR",
    "Authorization: Basic Co-payment 20 EUR",
    "Authorization: Basic Co-payment",
    "Authorization: Basic Insurance",
    "Authorization: Basic Optional extras",
    "Authorization: Bearer of this letter may collect the parcel",
    "Payment authorization: token 045123 Date 2026-03-14",
    '"Authorization": "Basic membership"',
    '"Cookie": "chocolate chip"',
    "tar -b 20 archive, x -b y = 3",
    "Cookie: 200 g sugar; bake 12 min | 24 pieces",
    "Cookies\nsession=2 hours",
])
def test_words_that_only_look_like_a_header_stay(text):
    assert redact_document(text) == text


def test_only_the_login_is_taken_out_of_a_quoted_header():
    assert redact_document('{"Authorization": "Bearer tulipraven", "Total": "312.40"}') == f'{{"Authorization": "Bearer {MARK}", "Total": "312.40"}}'
    assert redact_document('curl -b "sid=tulip" https://example.com') == f'curl -b "{MARK}" https://example.com'


def test_a_long_header_in_a_document_takes_no_time():
    began = time.perf_counter()
    for text in ("Cookie: a=b" + "; c" * 20_000, "Cookie: a=b;" + " " * 60_000, "Authorization:" + " " * 60_000, "Cookie: a=" + "=;" * 30_000,
                 "cookie:" * 9_000, 'cookie="' * 8_000, "curl" + " -b a" * 12_000, "Authorization: Token " * 3_000, "-b \t" * 15_000):
        redact_document(text)
    assert time.perf_counter() - began < 5
