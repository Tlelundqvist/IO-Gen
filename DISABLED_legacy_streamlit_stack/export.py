from __future__ import annotations

import re
import zipfile
from io import BytesIO

from models import Project

_SAFE_NAME = re.compile(r"[^\w\-.]")


def _project_folder(project: Project) -> str:
    name = project.name.strip() or "Project"
    return _SAFE_NAME.sub("_", name)


def _route(block_name: str, project_folder: str, project_name: str) -> str | None:
    """Return the ZIP-internal path for a block, or None to skip."""
    if block_name.startswith("GVL_"):
        return f"{project_folder}/GVL/{block_name}.st"
    if block_name == "CALC":
        safe = _SAFE_NAME.sub("_", project_name.strip() or "Project")
        return f"{project_folder}/LOGIC/CALC_{safe}.st"
    return None


def generate_project_zip(project: Project, outputs: dict[str, str]) -> bytes:
    """Pack rendered outputs into an in-memory ZIP.

    Structure:
        <ProjectName>/
            GVL/
                GVL_*.st        (one per GVL_* key in outputs)
            LOGIC/
                CALC_<Name>.st  (only if CALC key present)

    Keys not matching GVL_* or CALC are silently skipped.
    """
    folder = _project_folder(project)
    buf = BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for block_name, content in outputs.items():
            path = _route(block_name, folder, project.name)
            if path is None:
                continue
            zf.writestr(path, content.encode("utf-8"))
    return buf.getvalue()
