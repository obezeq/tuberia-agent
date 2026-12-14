"""Keeps keys out of everything that leaves for Langfuse."""

import re

from langfuse.types import MaskOtelSpansParams, MaskOtelSpansResult, OtelSpanPatch
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.trace import SpanKind
from opentelemetry.util.types import AttributeValue

REDACTED = "[KEY]"

# No word boundary in front: JSON writes a line break as `\n`, so a key on a new line follows the letter n.
_KEY = re.compile(
    r"[sp]k-(?:or|lf|ant|proj)-[\w-]{8,}"  # OpenRouter, Langfuse and other model providers
    r"|tbr_(?:live|test)_\w+"  # TuberIA
    r"|(?:Bearer|Basic)\s+[\w.~+/-]{20,}=*"  # any other key inside an authorization header
)


def redact(text: str) -> str:
    return _KEY.sub(REDACTED, text)


def mask_spans(*, params: MaskOtelSpansParams) -> MaskOtelSpansResult:
    """Langfuse calls this on every batch just before sending it."""
    patches = {}
    for identifier, span in params.spans.items():
        changed = {name: redact(str(value)) for name, value in span.attributes.items() if _holds_key(value)}
        if changed:
            patches[identifier] = OtelSpanPatch(set_attributes=changed)
    return MaskOtelSpansResult(span_patches=patches)


def _holds_key(value: AttributeValue) -> bool:
    return _KEY.search(str(value)) is not None


def should_export(span: ReadableSpan) -> bool:
    """Our own spans and the library calls of a run, seen once from the client side.

    A library call without a parent belongs to no traced run, so it would be a trace of its own.
    Masking can not reach a span's name, status text or events. A key there costs the whole span.
    """
    attributes = span.attributes or {}
    ours = span.instrumentation_scope is not None and span.instrumentation_scope.name == "langfuse-sdk"
    library_call = (
        span.kind is SpanKind.CLIENT and "gen_ai.tool.name" in attributes and span.parent is not None
    )
    unmasked = [span.name, span.status.description, *(dict(event.attributes or {}) for event in span.events)]
    return (ours or library_call) and not _holds_key(str(unmasked))
