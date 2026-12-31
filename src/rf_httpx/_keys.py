"""Secret-masking building blocks: which key names mark a value as a credential.

The markers, the key lists and ``mask`` are shared by the redaction of logs, HAR files and failure messages.
Each caller keeps its own replacement text and its own key-versus-value policy.
"""

import re

REDACTED = "[REDACTED]"

# Compact (lower case, letters and digits only) fragments that mark a key name as a credential.
CORE_MARKERS = (
    "authorization",
    "password",
    "passwd",
    "passphrase",
    "pwd",
    "secret",
    "token",
    "apikey",
    "privatekey",
    "credential",
    "bearer",
    "cookie",
)
# Broader fragments for evidence capture, where over-masking is cheaper than leaking.
EXTENDED_MARKERS = ("session", "signature", "csrf", "xsrf", "private")
# Short words are matched whole so "pin" does not hide "shipping".
WHOLE_WORDS = frozenset({"pin", "otp", "cvv", "ssn", "card", "pwd"})
# Exact compact key names of JSON body fields that carry a credential.
SECRET_KEY_NAMES = frozenset(
    {
        "password",
        "passwd",
        "passphrase",
        "pwd",
        "token",
        "accesstoken",
        "refreshtoken",
        "idtoken",
        "authtoken",
        "sessiontoken",
        "apikey",
        "xapikey",
        "secret",
        "clientsecret",
        "secretkey",
        "privatekey",
        "authorization",
        "proxyauthorization",
        "credential",
        "credentials",
        "cookie",
        "setcookie",
    }
)

# Key names for ``key=value`` / ``"key": "value"`` text.
KEY_PATTERN = r"password|passwd|pwd|secret|token|api[_-]?key|authorization"

JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b")
BEARER = re.compile(r"(?i)\b(bearer|basic)(\s+)[^\s<\"'&]+")
_URL_CREDENTIALS = re.compile(r"(://[^/\s:@]+:)[^/\s@]+(?=@)")
_QUOTED_PAIR = re.compile(rf"""(?i)((?:{KEY_PATTERN})["']?\s*[:=]\s*)(["'])(.*?)\2""")
_BARE_PAIR = re.compile(rf"""(?i)((?:{KEY_PATTERN})["']?\s*[:=]\s*["']?)[^\s,;"'}}]+""")
_FIELD = re.compile(
    r"pass(?:word|code|wd)?\b|pass(?:word|code)|\bpin\b|secret|token|\botp\b|cvv|card|security code",
    re.IGNORECASE,
)


def compact_key(name: object) -> str:
    """Lower case letters and digits only: ``apiKey``, ``api_key`` and ``API-KEY`` all give ``apikey``."""
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def is_secret_key(name: object, *, extended: bool = False) -> bool:
    """True when a header, parameter, setting or keyword name looks like it carries a secret.

    ``extended`` adds session, signature, CSRF and short whole words such as ``pin`` and ``card``.
    """
    key = compact_key(name)
    if any(marker in key for marker in CORE_MARKERS):
        return True
    if not extended:
        return False
    if any(marker in key for marker in EXTENDED_MARKERS):
        return True
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", str(name))
    words = set(re.sub(r"[^a-z0-9]+", "-", spaced.lower()).strip("-").split("-"))
    return bool(words & WHOLE_WORDS)


def is_secret_field(label: str) -> bool:
    """True when a form field's label or locator says a typed value is a secret, not test data."""
    return bool(_FIELD.search(label))


def mask(text: str, replacement: str = REDACTED, *, keep_quotes: bool = False) -> str:
    """*text* with bearer/basic credentials, JWTs and ``key=value`` secret pairs replaced.

    ``keep_quotes`` leaves the quotes around a masked quoted value in place.
    """
    text = JWT.sub(replacement, text)
    text = _URL_CREDENTIALS.sub(lambda m: f"{m.group(1)}{replacement}", text)
    text = BEARER.sub(lambda m: f"{m.group(1)}{m.group(2)}{replacement}", text)
    if keep_quotes:
        text = _QUOTED_PAIR.sub(
            lambda m: f"{m.group(1)}{m.group(2)}{replacement}{m.group(2)}", text
        )
        return _BARE_PAIR.sub(lambda m: f"{m.group(1)}{replacement}", text)
    return re.sub(
        rf"""(?i)\b({KEY_PATTERN})(["']?\s*[:=]\s*)("[^"]*"|'[^']*'|[^\s,;]+)""",
        lambda m: f"{m.group(1)}{m.group(2)}{replacement}",
        text,
    )
