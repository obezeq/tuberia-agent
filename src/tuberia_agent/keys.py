"""What a key looks like, to keep it out of everything that is shown or sent."""

import re

REDACTED = "[KEY]"

# No word boundary in front: JSON writes a line break as `\n`, so a key on a new line follows the letter n.
_KEY = re.compile(
    r"[sp]k-(?:or|lf|ant|proj)-[\w-]{8,}"  # OpenRouter, Langfuse and other model providers
    r"|tbr_(?:live|test)_[\w-]+"  # TuberIA
    r"|(?:Bearer|Basic)\s+[\w.~+/-]{20,}=*"  # any other key inside an authorization header
)


def redact(text: str) -> str:
    return _KEY.sub(REDACTED, text)


def holds_key(text: str) -> bool:
    return _KEY.search(text) is not None
