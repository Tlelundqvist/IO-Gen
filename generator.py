from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from addressing import apply_derived_addresses
from models import (
    GeneratedBlock,
    GeneratedVariable,
    GenerationProfile,
    Project,
    Signal,
    SignalType,
)
from rules import format_pattern, generate_variables


ROLE_SECTIONS = [
    ("primary", "Physical and internal declarations"),
    ("raw", "Analog RAW input declarations"),
    ("engineering", "Scaled engineering values"),
    ("scaling", "Scaling constants and helper values"),
    ("alarm", "Alarm and diagnostic flags"),
]

_INVALID_IDENT = re.compile(r"[^A-Za-z0-9_]")
_LEADING_NON_ALPHA = re.compile(r"^[^A-Za-z_]+")


def normalize_gvl_group(name: str) -> str:
    """Normalize a raw group name to a valid CODESYS identifier.

    Single authoritative normalization — callers must not normalize again.
    """
    cleaned = _INVALID_IDENT.sub("_", name.strip())
    cleaned = _LEADING_NON_ALPHA.sub("", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "GVL_IO"


def main_group_for_signal(signal: Signal, profile: GenerationProfile) -> str:
    """Return the normalized GVL block name for a signal.

    This is the single point where normalize_gvl_group is called.
    Callers must NOT normalize the returned value a second time.
    """
    if profile.grouping_strategy in ("by_signal_type", "by_category"):
        # Already a valid identifier — no normalization needed.
        return f"GVL_IO_{signal.signal_type.value}"
    if profile.grouping_strategy == "by_group":
        return normalize_gvl_group(signal.group or profile.default_gvl_name)
    # "one_gvl", "by_target_gvl", and any unrecognized strategy.
    return normalize_gvl_group(signal.target_gvl or profile.default_gvl_name)


def declaration_sort_key(variable: GeneratedVariable) -> tuple[int, str, str]:
    """Stable sort key for GeneratedVariable. Never crashes on None address."""
    _role_rank = {"primary": 0, "raw": 1, "engineering": 2, "scaling": 3, "alarm": 4}
    return (
        _role_rank.get(variable.role, 99),
        variable.address or "",
        variable.name or "",
    )


def group_declarations(
    signals: list[Signal],
    profile: GenerationProfile,
) -> dict[str, list[GeneratedVariable]]:
    """Bucket signals into GVL blocks and generate all variable declarations.

    Contract:
    - Accepts the signal list directly — no internal project fetch.
    - Block name comes from main_group_for_signal (already normalized); not touched again.
    - Main declaration is always present; raw/engineering are additive on top.
    - Variables within each block are sorted via declaration_sort_key.
    """
    buckets: dict[str, list[GeneratedVariable]] = {}
    for signal in signals:
        if not signal.include_in_output:
            continue
        block_name = main_group_for_signal(signal, profile)  # normalized once
        # generate_variables always emits the main declaration first;
        # raw/engineering/scaling/alarm follow as additional variables.
        variables = generate_variables(signal, profile)
        buckets.setdefault(block_name, []).extend(variables)
    for variables in buckets.values():
        variables.sort(key=declaration_sort_key)
    return buckets


# ---------------------------------------------------------------------------
# CALC generation
# ---------------------------------------------------------------------------

def _calc_lines(signals: list[Signal], profile: GenerationProfile) -> Iterator[str]:
    """Yield one scaling assignment per qualifying AI signal."""
    for signal in signals:
        if not signal.include_in_output:
            continue
        if signal.signal_type != SignalType.AI:
            continue
        if not (signal.scaling_enabled and signal.raw_enabled):
            continue
        eu_name = format_pattern(profile.naming.engineering_pattern, signal)
        raw_name = format_pattern(profile.naming.raw_pattern, signal)
        raw_min = profile.scaling.raw_min_default
        raw_max = profile.scaling.raw_max_default
        eu_min = profile.scaling.eu_min_default
        eu_max = profile.scaling.eu_max_default
        yield (
            f"{eu_name} := ({raw_name} - {raw_min!r})"
            f" / ({raw_max!r} - {raw_min!r})"
            f" * ({eu_max!r} - {eu_min!r}) + {eu_min!r};"
        )


def _has_executable_statements(code: str) -> bool:
    """Return True only when code contains at least one non-comment, non-blank line.

    Pure comment or whitespace-only output must NOT trigger file generation.
    """
    for line in code.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("(*") or stripped.startswith("//"):
            continue
        return True
    return False


def render_calc(project: Project) -> str | None:
    """Generate scaling calculation body.

    Returns None when:
    - emit_helpers is disabled, or
    - no qualifying signals exist, or
    - the resulting code contains only comments (guards against accidental blank output).
    """
    profile = project.generation_profile
    if not profile.scaling.emit_helpers:
        return None
    executable = list(_calc_lines(project.signals, profile))
    if not executable:
        return None
    body = "\n".join(executable)
    if not _has_executable_statements(body):
        return None
    return "(* Scaling calculations \x2014 auto-generated *)\n" + body + "\n"


# ---------------------------------------------------------------------------
# Template rendering
# ---------------------------------------------------------------------------

def _template_env(template_dir: str | Path | None = None) -> Environment:
    directory = Path(template_dir) if template_dir else Path(__file__).parent / "templates"
    return Environment(
        loader=FileSystemLoader(str(directory)),
        autoescape=select_autoescape(enabled_extensions=()),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def render_block(
    block: GeneratedBlock,
    project: Project,
    template_name: str = "codesys_gvl.st.j2",
) -> str:
    template = _template_env().get_template(template_name)
    return template.render(
        block=block,
        profile=project.generation_profile,
        role_sections=ROLE_SECTIONS,
    )


def render_project(project: Project) -> dict[str, str]:
    """Generate all output for the project.

    Signals fetched once and passed through — no redundant re-fetching.
    Group names normalized once inside group_declarations via main_group_for_signal.
    CALC block included only when executable statements exist.
    Hardware-derived addresses applied when channel assignments exist; no-op otherwise.
    """
    project = apply_derived_addresses(project)
    profile = project.generation_profile
    signals = project.signals  # single access point

    buckets = group_declarations(signals, profile)
    result: dict[str, str] = {
        block_name: render_block(GeneratedBlock(name=block_name, variables=variables), project)
        for block_name, variables in buckets.items()
    }

    calc = render_calc(project)
    if calc is not None:
        result["CALC"] = calc

    return result
