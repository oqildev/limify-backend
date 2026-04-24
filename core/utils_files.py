import re
import os
from typing import Iterable


_SAFE_CHARS_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def sanitize_filename(name: str, *, lower: bool = True, max_len: int = 180) -> str:
    """
    Make a user-provided filename safe for storage and URLs:
    - strips directories (only basename)
    - replaces disallowed chars with '-'
    - collapses repeats, trims leading/trailing dots and dashes
    - optionally lowercases
    - preserves extension
    """
    if not name:
        return "file"
    base = os.path.basename(name)
    if lower:
        base = base.lower()
    # Replace any disallowed chars
    base = _SAFE_CHARS_RE.sub("-", base)
    # Collapse duplicate '-' and '.'
    base = re.sub(r"-+", "-", base)
    base = re.sub(r"\.+", ".", base)
    base = base.strip(".-_") or "file"
    if len(base) > max_len:
        root, ext = os.path.splitext(base)
        keep = max(1, max_len - len(ext))
        base = root[:keep] + ext
    return base or "file"


def build_key(*parts: Iterable[str]) -> str:
    """
    Join S3 key parts safely, preventing traversal and duplicate slashes.
    Each part is sanitized similar to path segments, not full filenames.
    """
    clean_parts: list[str] = []
    for p in parts:
        if p is None:
            continue
        s = str(p).strip().replace("\\", "/")
        # Remove leading/trailing slashes and any parent traversal
        s = s.strip("/")
        s = s.replace("../", "").replace("..", "")
        # Sanitize segment characters (allow alnum, -, _, .)
        s = _SAFE_CHARS_RE.sub("-", s)
        if s:
            clean_parts.append(s)
    return "/".join(clean_parts)
