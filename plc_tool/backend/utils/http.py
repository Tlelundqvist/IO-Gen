import re
import unicodedata
from urllib.parse import quote
from pathlib import Path

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_FALLBACK_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def content_disposition_attachment(filename: str) -> str:
    cleaned = _CONTROL_CHARS_RE.sub(" ", filename).strip() or "download"
    fallback = _ascii_fallback(cleaned)
    encoded = quote(cleaned, safe="")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"


def _ascii_fallback(value: str) -> str:
    path = Path(value)
    stem = _sanitize_ascii_fragment(path.stem)
    suffix = _sanitize_ascii_fragment(path.suffix, strip_dots=False)
    return f"{stem}{suffix}" if suffix else stem


def _sanitize_ascii_fragment(value: str, *, strip_dots: bool = True) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    sanitized = _FALLBACK_SAFE_RE.sub("_", normalized)
    sanitized = re.sub(r"_+", "_", sanitized)
    if strip_dots:
        sanitized = sanitized.strip("._")
    else:
        sanitized = sanitized.strip("_")
    return sanitized or "download"
