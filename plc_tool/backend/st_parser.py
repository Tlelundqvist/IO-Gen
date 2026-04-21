from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class ParsedSignal:
    name: str
    plc_data_type: str
    address: str
    normal_state: str
    comment: str
    raw_enabled: bool
    signal_type: str


# ---------------------------------------------------------------------------
# Compiled patterns
# ---------------------------------------------------------------------------

_DECL_RE = re.compile(
    r"^\s*(\w+)"                         # capture: variable name
    r"(?:\s+AT\s+(%[IQ][XW][\d.]+))?"   # capture: optional AT address
    r"\s*:\s*"
    r"(\w+)"                             # capture: data type
    r"\s*;"
    r"(.*)"                              # capture: rest of line (comment area)
)

_BLOCK_COMMENT_RE = re.compile(r"\(\*.*?\*\)")
_LINE_COMMENT_RE = re.compile(r"//.*$")
_ATTRIBUTE_RE = re.compile(r"^\s*\{attribute\b", re.IGNORECASE)
_NORMAL_STATE_RE = re.compile(r"\b(NO|NC)\b")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _infer_signal_type(address: str) -> str:
    if address.startswith("%IX"):
        return "DI"
    if address.startswith("%QX"):
        return "DO"
    if address.startswith("%IW"):
        return "AI"
    if address.startswith("%QW"):
        return "AO"
    return "INTERNAL"


def _extract_comment(rest: str) -> str:
    m = _BLOCK_COMMENT_RE.search(rest)
    if m:
        return m.group(0)[2:-2].strip()
    m = _LINE_COMMENT_RE.search(rest)
    if m:
        return m.group(0)[2:].strip()
    return ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_st_block(text: str) -> list[ParsedSignal]:
    """
    Parse a VAR_GLOBAL block (or excerpt) and return one ParsedSignal per
    valid declaration.  Never raises — returns [] on any parse failure.
    """
    try:
        if not isinstance(text, str):
            return []

        results: list[ParsedSignal] = []
        prev_attribute = False

        for line in text.splitlines():
            stripped = line.strip()

            if not stripped:
                continue

            if _ATTRIBUTE_RE.match(stripped):
                prev_attribute = True
                continue

            m = _DECL_RE.match(stripped)
            if not m:
                # Non-declaration line (VAR_GLOBAL, END_VAR, lone comment…)
                # Reset attribute flag only when it is clearly a new context.
                if not stripped.startswith("(*") and not stripped.startswith("//"):
                    prev_attribute = False
                continue

            name, address, dtype, rest = m.groups()
            address = address or ""

            comment = _extract_comment(rest)

            ns_match = _NORMAL_STATE_RE.search(comment)
            normal_state = ns_match.group(1) if ns_match else ""

            raw_in_name = "_RAW" in name or "_Raw" in name
            raw_enabled = prev_attribute and raw_in_name

            results.append(ParsedSignal(
                name=name,
                plc_data_type=dtype,
                address=address,
                normal_state=normal_state,
                comment=comment,
                raw_enabled=raw_enabled,
                signal_type=_infer_signal_type(address),
            ))
            prev_attribute = False

        return results
    except Exception:
        return []
