# PLC Tool Professional Grade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Elevate plc_tool from prototype to professional-grade PLC variable list application across four phases: fix stubs, add core quality, add professional features, and polish.

**Architecture:** FastAPI backend with SQLModel/SQLite, Alpine.js + Tailwind frontend in `backend/static/`. All backend changes tested with in-memory SQLite using `make_client()` pattern. Frontend changes are manual-tested in browser (no JS unit test framework).

**Tech Stack:** Python 3.11+, FastAPI, SQLModel, SQLite, openpyxl, Alpine.js, Tailwind CSS (JIT).

---

## File Map

| Action | Path |
|--------|------|
| Modify | `plc_tool/backend/routers/generate.py` |
| Modify | `plc_tool/backend/routers/reports.py` |
| Modify | `plc_tool/backend/routers/gvl.py` |
| Modify | `plc_tool/backend/main.py` |
| Modify | `plc_tool/backend/static/app.js` |
| Modify | `plc_tool/backend/static/index.html` |
| Modify | `plc_tool/backend/static/components/gvl_editor.js` |
| Modify | `plc_tool/backend/static/components/hardware.js` |
| Modify | `plc_tool/requirements.txt` |
| Create | `plc_tool/tests/test_generate_project.py` |
| Create | `plc_tool/tests/test_reports.py` |
| Create | `plc_tool/tests/test_gvl_validation.py` |
| Create | `plc_tool/tests/test_import.py` |
| Delete | `plc_tool/frontend/` (entire directory — dead duplicate of `backend/static/`) |

---

## Phase 1 — P0 Blockers

---

### Task 1: Fix project-level GVL generation stub

**Files:**
- Modify: `plc_tool/backend/routers/generate.py:74-86`
- Create: `plc_tool/tests/test_generate_project.py`

The `POST /api/projects/{project_id}/gvl` endpoint currently returns `{"gvl": ""}`. Fix it to generate a VAR_GLOBAL block per GVL block, using the same `_derived_addresses_for_block` logic already used by the single-block endpoint.

- [ ] **Step 1: Write the failing test**

```python
# plc_tool/tests/test_generate_project.py
from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import generate, gvl


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(gvl.router, prefix="/api/gvl")
    app.include_router(generate.router, prefix="/api")
    return TestClient(app), session


def test_generate_project_gvl_returns_all_blocks():
    client, session = make_client()
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    b1 = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    b2 = GVLBlock(project_id=project.id, name="GVL_COM", gvl_type="IO")
    session.add(b1)
    session.add(b2)
    session.commit()
    session.refresh(b1)
    session.refresh(b2)
    session.add(Signal(gvl_block_id=b1.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI"))
    session.add(Signal(gvl_block_id=b2.id, name="COM_Ready", plc_data_type="BOOL", signal_type="INTERNAL"))
    session.commit()

    response = client.post(f"/api/projects/{project.id}/gvl")
    assert response.status_code == 200
    data = response.json()
    assert "blocks" in data
    assert len(data["blocks"]) == 2
    names = [b["name"] for b in data["blocks"]]
    assert "GVL_IO" in names
    assert "GVL_COM" in names
    codes = [b["code"] for b in data["blocks"]]
    assert any("DI_Start" in c for c in codes)
    assert any("COM_Ready" in c for c in codes)
    assert any("VAR_GLOBAL" in c for c in codes)
    assert any("END_VAR" in c for c in codes)


def test_generate_project_gvl_empty_project():
    client, session = make_client()
    project = Project(name="Empty")
    session.add(project)
    session.commit()
    session.refresh(project)

    response = client.post(f"/api/projects/{project.id}/gvl")
    assert response.status_code == 200
    assert response.json()["blocks"] == []
```

- [ ] **Step 2: Run to verify failure**

```
cd C:/_Repos/IO-Gen && python -m pytest plc_tool/tests/test_generate_project.py -v
```
Expected: FAIL — `"blocks" not in data` (current response is `{"project_id": ..., "signal_count": ..., "gvl": ""}`)

- [ ] **Step 3: Replace the stub in `generate.py` lines 74–86**

Replace:
```python
@router.post("/projects/{project_id}/gvl")
def generate_gvl(project_id: int, session: SessionDep) -> dict:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    block_ids = [block.id for block in blocks]
    signals = []
    if block_ids:
        signals = session.exec(select(Signal).where(Signal.gvl_block_id.in_(block_ids))).all()  # type: ignore[attr-defined]

    return {"project_id": project_id, "signal_count": len(signals), "gvl": ""}
```

With:
```python
@router.post("/projects/{project_id}/gvl")
def generate_gvl(project_id: int, session: SessionDep) -> dict:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    result_blocks = []
    for block in blocks:
        signals = session.exec(
            select(Signal)
            .where(Signal.gvl_block_id == block.id)
            .order_by(Signal.sort_order, Signal.id)
        ).all()
        derived_addresses = _derived_addresses_for_block(block.id, session)
        lines = [f"VAR_GLOBAL (* {block.name} *)"]
        for signal in signals:
            resolved_address = derived_addresses.get(signal.id, signal.address)
            address = f" AT {resolved_address}" if resolved_address else ""
            comment = f" // {signal.description}" if signal.description else ""
            lines.append(f"    {signal.name}{address} : {signal.plc_data_type};{comment}")
        lines.append("END_VAR")
        result_blocks.append({"name": block.name, "code": "\n".join(lines)})
    return {"project_id": project_id, "blocks": result_blocks}
```

- [ ] **Step 4: Run to verify pass**

```
python -m pytest plc_tool/tests/test_generate_project.py -v
```
Expected: PASS

- [ ] **Step 5: Commit**

```
git add plc_tool/backend/routers/generate.py plc_tool/tests/test_generate_project.py
git commit -m "fix: implement project-level GVL code generation"
```

---

### Task 2: Fix project IO test XLSX stub

**Files:**
- Modify: `plc_tool/backend/routers/reports.py:17-30`
- Create: `plc_tool/tests/test_reports.py`

`GET /api/reports/projects/{project_id}/io-test` currently returns `{}`. The per-GVL implementation at line 44 already works — replicate the pattern across all blocks in the project.

- [ ] **Step 1: Write the failing test**

```python
# plc_tool/tests/test_reports.py
from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import reports


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(reports.router, prefix="/api/reports")
    return TestClient(app), session


def _seed(session: Session) -> Project:
    project = Project(name="PlantA")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    session.add(Signal(gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI", description="Start PB"))
    session.commit()
    return project


def test_project_io_test_returns_xlsx():
    client, session = make_client()
    project = _seed(session)

    response = client.get(f"/api/reports/projects/{project.id}/io-test")
    assert response.status_code == 200
    assert "openxmlformats" in response.headers["content-type"]
    assert "attachment" in response.headers.get("content-disposition", "")
    assert "PlantA_io_test.xlsx" in response.headers.get("content-disposition", "")


def test_project_io_test_404_unknown_project():
    client, session = make_client()
    response = client.get("/api/reports/projects/9999/io-test")
    assert response.status_code == 404


def test_project_csv_returns_all_signals():
    client, session = make_client()
    project = _seed(session)

    response = client.get(f"/api/reports/projects/{project.id}/export-csv")
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "DI_Start" in response.text
    assert "GVL_IO" in response.text
    assert "attachment" in response.headers.get("content-disposition", "")


def test_project_csv_headers_present():
    client, session = make_client()
    project = _seed(session)

    response = client.get(f"/api/reports/projects/{project.id}/export-csv")
    first_line = response.text.splitlines()[0]
    assert "Name" in first_line
    assert "SignalType" in first_line
```

- [ ] **Step 2: Run to verify failure**

```
python -m pytest plc_tool/tests/test_reports.py -v
```
Expected: FAIL — both xlsx and csv tests fail (stubs return `{}`)

- [ ] **Step 3: Replace both stubs in `reports.py`**

Replace entire `reports.py` content with:
```python
from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/projects/{project_id}/io-test")
def io_test_report(project_id: int, session: SessionDep) -> Response:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    workbook = Workbook()
    first = True
    for block in blocks:
        if first:
            sheet = workbook.active
            sheet.title = block.name[:31]
            first = False
        else:
            sheet = workbook.create_sheet(title=block.name[:31])
        sheet.append(["Tag", "Signal Type", "PLC Type", "Address", "Description"])
        signals = session.exec(
            select(Signal)
            .where(Signal.gvl_block_id == block.id)
            .order_by(Signal.sort_order, Signal.id)
        ).all()
        for s in signals:
            sheet.append([s.name, s.signal_type, s.plc_data_type, s.address, s.description])
    if first:
        workbook.active.title = "Signals"
    buffer = BytesIO()
    workbook.save(buffer)
    filename = f"{project.name}_io_test.xlsx"
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/export-csv")
def export_csv(project_id: int, session: SessionDep) -> Response:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    blocks_list = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    block_names = {b.id: b.name for b in blocks_list}
    signals = _signals_for_project(project_id, session)
    lines = ["GVL;Name;SignalType;DataType;Address;Description;System;EngineeringUnit"]
    for s in signals:
        lines.append(";".join([
            _csv_escape(block_names.get(s.gvl_block_id, "")),
            _csv_escape(s.name),
            _csv_escape(s.signal_type),
            _csv_escape(s.plc_data_type),
            _csv_escape(s.address),
            _csv_escape(s.description),
            _csv_escape(s.system),
            _csv_escape(s.engineering_unit),
        ]))
    return Response(
        content="\n".join(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{project.name}_signals.csv"'},
    )


@router.get("/gvl/{gvl_block_id}/io-test")
def gvl_io_test_report(gvl_block_id: int, session: SessionDep) -> Response:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        raise HTTPException(status_code=404, detail="GVL block not found")
    signals = session.exec(
        select(Signal)
        .where(Signal.gvl_block_id == gvl_block_id)
        .order_by(Signal.sort_order, Signal.id)
    ).all()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "IO Test"
    sheet.append(["Tag", "Signal Type", "PLC Type", "Address", "Description"])
    for s in signals:
        sheet.append([s.name, s.signal_type, s.plc_data_type, s.address, s.description])
    buffer = BytesIO()
    workbook.save(buffer)
    filename = f"{block.name}_io_test.xlsx"
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _signals_for_project(project_id: int, session: Session) -> list[Signal]:
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    block_ids = [b.id for b in blocks if b.id is not None]
    if not block_ids:
        return []
    return session.exec(
        select(Signal)
        .where(Signal.gvl_block_id.in_(block_ids))  # type: ignore[attr-defined]
        .order_by(Signal.gvl_block_id, Signal.sort_order, Signal.id)
    ).all()


def _csv_escape(value: str) -> str:
    if any(c in value for c in [";", '"', "\n", "\r"]):
        return '"' + value.replace('"', '""') + '"'
    return value
```

- [ ] **Step 4: Run to verify pass**

```
python -m pytest plc_tool/tests/test_reports.py -v
```
Expected: PASS all 4 tests

- [ ] **Step 5: Commit**

```
git add plc_tool/backend/routers/reports.py plc_tool/tests/test_reports.py
git commit -m "fix: implement project IO test XLSX and CSV signal export"
```

---

### Task 3: Signal delete confirmation dialogs

**Files:**
- Modify: `plc_tool/backend/static/components/gvl_editor.js:213-223`
- Modify: `plc_tool/backend/static/app.js:219-221`

No backend changes. No unit tests (browser-only). Currently `removeSignal` and `deleteSignal` delete without confirmation.

- [ ] **Step 1: Add confirm to `gvl_editor.js:removeSignal` (line 213)**

Add `if (!confirm(...)) return;` as first line:
```javascript
async removeSignal(row) {
  if (!confirm(`Delete signal "${row.name}"?`)) return;
  const oldSignals = [...this.signals];
  this.signals = this.signals.filter((signal) => signal.id !== row.id);
  try {
    await this.api("DELETE", `/api/gvl/signals/${row.id}`);
    this.selectedSignalIds = this.selectedSignalIds.filter((id) => id !== row.id);
    await this.loadProjectHardwareContext();
  } catch (error) {
    this.signals = oldSignals;
  }
},
```

- [ ] **Step 2: Add confirm to `app.js:deleteSignal` (line 219)**

```javascript
async deleteSignal(signal) {
  if (!confirm(`Delete signal "${signal.name}"?`)) return;
  await this.api("DELETE", `/api/gvl/signals/${signal.id}`);
  this.signals = this.signals.filter((item) => item.id !== signal.id);
},
```

- [ ] **Step 3: Manual test**

Start backend: `python -m uvicorn plc_tool.backend.main:app --reload`
Open browser → select a GVL → click delete on a signal → confirm dialog must appear → cancel must NOT delete.

- [ ] **Step 4: Commit**

```
git add plc_tool/backend/static/components/gvl_editor.js plc_tool/backend/static/app.js
git commit -m "fix: add confirmation dialog before signal deletion"
```

---

### Task 4: Duplicate signal name detection

**Files:**
- Modify: `plc_tool/backend/routers/gvl.py` — `create_signal`, `update_signal`, `batch_create_signals`
- Create: `plc_tool/tests/test_gvl_validation.py`

- [ ] **Step 1: Write failing tests**

```python
# plc_tool/tests/test_gvl_validation.py
from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import gvl


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(gvl.router, prefix="/api/gvl")
    return TestClient(app), session


def _seed_block(session: Session) -> GVLBlock:
    p = Project(name="P1")
    session.add(p)
    session.commit()
    session.refresh(p)
    b = GVLBlock(project_id=p.id, name="GVL_IO", gvl_type="IO")
    session.add(b)
    session.commit()
    session.refresh(b)
    return b


def test_duplicate_name_create_rejected():
    client, session = make_client()
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI"))
    session.commit()

    response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
        "name": "DI_Start", "plc_data_type": "BOOL", "signal_type": "DI"
    })
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_duplicate_name_update_rejected():
    client, session = make_client()
    block = _seed_block(session)
    s1 = Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI")
    s2 = Signal(gvl_block_id=block.id, name="DI_B", plc_data_type="BOOL", signal_type="DI")
    session.add(s1)
    session.add(s2)
    session.commit()
    session.refresh(s1)
    session.refresh(s2)

    response = client.put(f"/api/gvl/signals/{s2.id}", json={"name": "DI_A"})
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]


def test_same_name_update_allowed():
    client, session = make_client()
    block = _seed_block(session)
    s1 = Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI")
    session.add(s1)
    session.commit()
    session.refresh(s1)

    response = client.put(f"/api/gvl/signals/{s1.id}", json={"description": "Updated description"})
    assert response.status_code == 200


def test_duplicate_name_in_batch_rejected():
    client, session = make_client()
    block = _seed_block(session)

    response = client.post(f"/api/gvl/gvl/{block.id}/signals/batch", json={"signals": [
        {"name": "DI_A", "plc_data_type": "BOOL", "signal_type": "DI"},
        {"name": "DI_A", "plc_data_type": "BOOL", "signal_type": "DI"},
    ]})
    assert response.status_code == 409


def test_duplicate_address_create_rejected():
    client, session = make_client()
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", address="%IX0.0"))
    session.commit()

    response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
        "name": "DI_B", "plc_data_type": "BOOL", "signal_type": "DI", "address": "%IX0.0"
    })
    assert response.status_code == 409
    assert "already assigned" in response.json()["detail"]


def test_empty_address_no_conflict():
    client, session = make_client()
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_A", plc_data_type="BOOL", signal_type="DI", address=""))
    session.commit()

    response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
        "name": "DI_B", "plc_data_type": "BOOL", "signal_type": "DI", "address": ""
    })
    assert response.status_code == 201
```

- [ ] **Step 2: Run to verify failure**

```
python -m pytest plc_tool/tests/test_gvl_validation.py -v
```
Expected: FAIL — 409s not returned yet

- [ ] **Step 3: Add duplicate detection + address conflict to `gvl.py`**

Add after the imports at the top of `gvl.py`:
```python
import re

_IEC_IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
```

Add helper function before the endpoints:
```python
def _check_address_conflict(gvl_block_id: int, address: str, exclude_signal_id: int | None, session: Session) -> None:
    if not address:
        return
    stmt = select(Signal).where(Signal.gvl_block_id == gvl_block_id, Signal.address == address)
    if exclude_signal_id is not None:
        stmt = stmt.where(Signal.id != exclude_signal_id)
    conflict = session.exec(stmt).first()
    if conflict:
        raise HTTPException(
            status_code=409,
            detail=f"Address '{address}' already assigned to signal '{conflict.name}'",
        )
```

Replace `create_signal`:
```python
@router.post("/gvl/{gvl_id}/signals", response_model=SignalOut, status_code=201)
def create_signal(gvl_id: int, body: SignalCreate, session: SessionDep):
    _get_block_or_404(gvl_id, session)
    existing_name = session.exec(
        select(Signal).where(Signal.gvl_block_id == gvl_id, Signal.name == body.name)
    ).first()
    if existing_name:
        raise HTTPException(status_code=409, detail=f"Signal name '{body.name}' already exists in this GVL block")
    _check_address_conflict(gvl_id, body.address, None, session)
    signal = Signal(gvl_block_id=gvl_id, **body.model_dump())
    session.add(signal)
    session.commit()
    session.refresh(signal)
    return _signal_to_out(signal)
```

Replace `update_signal`:
```python
@router.put("/signals/{signal_id}", response_model=SignalOut)
def update_signal(signal_id: int, body: SignalUpdate, session: SessionDep):
    signal = _get_signal_or_404(signal_id, session)
    if body.name is not None and body.name != signal.name:
        conflict = session.exec(
            select(Signal).where(
                Signal.gvl_block_id == signal.gvl_block_id,
                Signal.name == body.name,
                Signal.id != signal_id,
            )
        ).first()
        if conflict:
            raise HTTPException(status_code=409, detail=f"Signal name '{body.name}' already exists in this GVL block")
    if body.address is not None and body.address != signal.address:
        _check_address_conflict(signal.gvl_block_id, body.address, signal_id, session)
    for field, value in body.model_dump(exclude_none=True).items():
        if field == "gvl_block_id":
            _get_block_or_404(value, session)
        setattr(signal, field, value)
    session.add(signal)
    session.commit()
    session.refresh(signal)
    return _signal_to_out(signal)
```

Replace `batch_create_signals`:
```python
@router.post("/gvl/{gvl_id}/signals/batch", response_model=list[SignalOut], status_code=201)
def batch_create_signals(gvl_id: int, body: SignalBatch, session: SessionDep):
    _get_block_or_404(gvl_id, session)
    existing_names = {
        s.name for s in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()
    }
    seen: set[str] = set()
    records = []
    for s in body.signals:
        if s.name in existing_names or s.name in seen:
            raise HTTPException(status_code=409, detail=f"Duplicate signal name '{s.name}'")
        seen.add(s.name)
        records.append(Signal(gvl_block_id=gvl_id, **s.model_dump()))
    for r in records:
        session.add(r)
    session.commit()
    for r in records:
        session.refresh(r)
    return [_signal_to_out(r) for r in records]
```

- [ ] **Step 4: Run to verify pass**

```
python -m pytest plc_tool/tests/test_gvl_validation.py -v
```
Expected: PASS all 6 tests

- [ ] **Step 5: Run full test suite to check no regressions**

```
python -m pytest plc_tool/tests/ -v
```
Expected: all existing tests still pass

- [ ] **Step 6: Commit**

```
git add plc_tool/backend/routers/gvl.py plc_tool/tests/test_gvl_validation.py
git commit -m "feat: detect duplicate signal names and address conflicts"
```

---

## Phase 2 — P1 Core Quality

---

### Task 5: File-based logging and generic exception handler

**Files:**
- Modify: `plc_tool/backend/main.py`

- [ ] **Step 1: Update `main.py`**

Replace the full file with:
```python
import logging
from contextlib import asynccontextmanager
from logging.handlers import TimedRotatingFileHandler
import os
from pathlib import Path
import sys

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from plc_tool.backend.database import init_db
from plc_tool.backend.routers import generate, gvl, hardware, modules, projects, reports


def _setup_logging() -> None:
    log_dir = Path.home() / ".plc_tool"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(
        str(log_dir / "plc_tool.log"),
        when="midnight",
        backupCount=7,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.root.addHandler(handler)
    logging.root.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _setup_logging()
    init_db()
    yield


app = FastAPI(title="PLC Tool", version="0.2.0", lifespan=lifespan)

app.include_router(projects.router, prefix="/api/projects", tags=["projects"])
app.include_router(gvl.router,      prefix="/api/gvl",      tags=["gvl"])
app.include_router(hardware.router, prefix="/api/hardware", tags=["hardware"])
app.include_router(modules.router,  prefix="/api/modules",  tags=["modules"])
app.include_router(generate.router, prefix="/api",          tags=["generate"])
app.include_router(reports.router,  prefix="/api/reports",  tags=["reports"])


@app.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    logging.exception("Unhandled: %s %s", request.method, request.url)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


def get_static_dir() -> Path:
    configured = os.environ.get("PLC_TOOL_STATIC_DIR")
    if configured:
        return Path(configured)
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS")) / "static"
    package_static = Path(__file__).parent / "static"
    if package_static.exists():
        return package_static
    return Path(__file__).parent.parent / "frontend"


_frontend = get_static_dir()
if _frontend.exists():
    app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="static")
```

- [ ] **Step 2: Verify existing tests still pass**

```
python -m pytest plc_tool/tests/ -v
```
Expected: all pass

- [ ] **Step 3: Commit**

```
git add plc_tool/backend/main.py
git commit -m "feat: add file-based logging and generic 500 exception handler"
```

---

### Task 6: Toast notification system

**Files:**
- Modify: `plc_tool/backend/static/app.js`
- Modify: `plc_tool/backend/static/index.html`

Replaces the invisible `this.error` string with visible toast notifications.

- [ ] **Step 1: Add toast state and method to `app.js`**

In `plcApp()`, add `toasts: []` to the data properties (next to `error: ""`):
```javascript
error: "",
toasts: [],
```

Add `showToast` method to `plcApp()`:
```javascript
showToast(message, type = "error") {
  const id = Date.now() + Math.random();
  this.toasts.push({ id, message, type });
  setTimeout(() => {
    this.toasts = this.toasts.filter((t) => t.id !== id);
  }, 4000);
},
```

- [ ] **Step 2: Update `api()` error path to call `showToast`**

Replace the `if (!response.ok)` block in `api()`:
```javascript
if (!response.ok) {
  const message = payload && payload.detail ? payload.detail : "Request failed";
  this.saveStatus = "Error";
  const text = Array.isArray(message) ? message.map((item) => item.msg).join(", ") : message;
  this.error = text;
  this.showToast(text, "error");
  throw new Error(text);
}
```

- [ ] **Step 3: Add toast container to `index.html`**

Add this inside `<div x-data="plcApp()" ...>`, just before the closing `</div>` tag of that element (look for `</div>` that closes the root Alpine div):

```html
    <!-- Toast notifications -->
    <div class="fixed bottom-4 right-4 z-50 flex flex-col gap-2" aria-live="polite">
      <template x-for="toast in toasts" :key="toast.id">
        <div
          class="flex max-w-sm items-start gap-3 rounded-lg px-4 py-3 text-sm shadow-lg"
          :class="toast.type === 'error' ? 'bg-red-600 text-white' : 'bg-zinc-900 text-white'"
        >
          <span x-text="toast.message" class="flex-1"></span>
          <button
            type="button"
            x-on:click="toasts = toasts.filter(t => t.id !== toast.id)"
            class="shrink-0 text-white/70 hover:text-white"
          >✕</button>
        </div>
      </template>
    </div>
```

- [ ] **Step 4: Manual test**

Start backend, try to create a signal with a duplicate name → red toast appears bottom-right for 4 seconds.

- [ ] **Step 5: Commit**

```
git add plc_tool/backend/static/app.js plc_tool/backend/static/index.html
git commit -m "feat: toast notification system for API errors"
```

---

### Task 7: IEC 61131-3 identifier validation

**Files:**
- Modify: `plc_tool/backend/static/components/gvl_editor.js:38-48` (`validationErrors`)
- Modify: `plc_tool/backend/routers/gvl.py` (`create_signal` — add regex guard)

`_IEC_IDENTIFIER` regex already added in Task 4. This task wires it into the `create_signal` endpoint AND adds the visual warning in the frontend editor.

- [ ] **Step 1: Add IEC check to `create_signal` in `gvl.py`**

After the `_get_block_or_404` call in `create_signal`, add:
```python
if not _IEC_IDENTIFIER.match(body.name):
    raise HTTPException(
        status_code=422,
        detail=f"Invalid identifier '{body.name}': must start with letter or underscore, contain only letters/digits/underscores",
    )
```

- [ ] **Step 2: Add test for invalid identifier**

In `plc_tool/tests/test_gvl_validation.py`, add:
```python
def test_invalid_identifier_rejected():
    client, session = make_client()
    block = _seed_block(session)

    for invalid in ["123Start", "DI-Start", "DI Start", ""]:
        response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
            "name": invalid, "plc_data_type": "BOOL", "signal_type": "DI"
        })
        assert response.status_code in (422, 409), f"Expected 422/409 for '{invalid}', got {response.status_code}"


def test_valid_identifier_accepted():
    client, session = make_client()
    block = _seed_block(session)

    for valid in ["DI_Start", "_Internal", "Pump01Run", "x"]:
        response = client.post(f"/api/gvl/gvl/{block.id}/signals", json={
            "name": valid, "plc_data_type": "BOOL", "signal_type": "DI"
        })
        assert response.status_code == 201, f"Expected 201 for '{valid}', got {response.status_code}"
```

- [ ] **Step 3: Run tests**

```
python -m pytest plc_tool/tests/test_gvl_validation.py -v
```
Expected: PASS

- [ ] **Step 4: Update `validationErrors` in `gvl_editor.js`**

Replace the existing `validationErrors` function:
```javascript
validationErrors(row) {
  const errors = [];
  if (!row.name || !row.name.trim()) {
    errors.push("Name required");
  } else if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(row.name.trim())) {
    errors.push("Invalid: letters/digits/underscores only, start with letter or underscore");
  }
  if (!row.signal_type) errors.push("Type required");
  if (!row.plc_data_type) errors.push("Data type required");
  return errors;
},
```

- [ ] **Step 5: Commit**

```
git add plc_tool/backend/routers/gvl.py plc_tool/backend/static/components/gvl_editor.js plc_tool/tests/test_gvl_validation.py
git commit -m "feat: IEC 61131-3 identifier validation on signal name"
```

---

### Task 8: Modbus scale factor in CSV export

**Files:**
- Modify: `plc_tool/backend/routers/generate.py:211-227` (`export_modbus_csv`)

Currently scale_factor is stored but not exported. Add it as a column so integrators can use it in their SCADA.

- [ ] **Step 1: Update `export_modbus_csv` headers and rows**

Replace lines 211-227 in `generate.py`:
```python
    lines = ["Tag;RegisterType;Address;DataType;ScaleFactor;Description"]
    for mapping in mappings:
        signal = signals.get(mapping.signal_id)
        tag = signal.name if signal else ""
        description = signal.description if signal else ""
        lines.append(";".join([
            _csv_cell(tag),
            _csv_cell(mapping.register_type),
            str(mapping.register_address),
            _csv_cell(mapping.data_type),
            str(mapping.scale_factor),
            _csv_cell(description),
        ]))
```

- [ ] **Step 2: Manual test**

Export Modbus CSV from a GVL with mappings → verify ScaleFactor column present with correct values.

- [ ] **Step 3: Commit**

```
git add plc_tool/backend/routers/generate.py
git commit -m "fix: include scale_factor in Modbus CSV export"
```

---

### Task 9: Remove dead frontend/ directory

**Files:**
- Delete: `plc_tool/frontend/` (entire directory)

`backend/static/` is the live frontend. `frontend/` is an unused duplicate. `main.py` falls back to `frontend/` only when `backend/static/` is absent — that never happens in normal operation.

- [ ] **Step 1: Delete the directory**

```bash
rm -rf C:/_Repos/IO-Gen/plc_tool/frontend/
```

- [ ] **Step 2: Verify app still starts**

```
python -m uvicorn plc_tool.backend.main:app --reload
```
Open `http://localhost:8000` — app loads normally.

- [ ] **Step 3: Commit**

```
git add -A
git commit -m "chore: remove dead duplicate frontend/ directory"
```

---

## Phase 3 — P2 Professional Features

---

### Task 10: CSV signal import endpoint

**Files:**
- Modify: `plc_tool/requirements.txt`
- Modify: `plc_tool/backend/routers/gvl.py`
- Modify: `plc_tool/backend/static/components/gvl_editor.js`
- Modify: `plc_tool/backend/static/index.html`
- Create: `plc_tool/tests/test_import.py`

CSV format matches the export from Task 2: `GVL;Name;SignalType;DataType;Address;Description;System;EngineeringUnit` (header row, semicolon-delimited). Import silently skips duplicates and invalid identifiers.

- [ ] **Step 1: Add python-multipart to requirements.txt**

```
fastapi
uvicorn[standard]
sqlmodel
openpyxl
jinja2
httpx
python-multipart
```

Install: `pip install python-multipart`

- [ ] **Step 2: Write the failing test**

```python
# plc_tool/tests/test_import.py
import io
from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal
from plc_tool.backend.routers import gvl


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(gvl.router, prefix="/api/gvl")
    return TestClient(app), session


def _seed_block(session: Session) -> GVLBlock:
    p = Project(name="P1")
    session.add(p)
    session.commit()
    session.refresh(p)
    b = GVLBlock(project_id=p.id, name="GVL_IO", gvl_type="IO")
    session.add(b)
    session.commit()
    session.refresh(b)
    return b


CSV_VALID = (
    "GVL;Name;SignalType;DataType;Address;Description;System;EngineeringUnit\n"
    "GVL_IO;DI_Start;DI;BOOL;%IX0.0;Start pushbutton;PUMP;;\n"
    "GVL_IO;AI_Pressure;AI;REAL;%IW0;Discharge pressure;PUMP;bar\n"
)


def test_import_csv_creates_signals():
    client, session = make_client()
    block = _seed_block(session)

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(CSV_VALID.encode()), "text/csv")},
    )
    assert response.status_code == 201
    data = response.json()
    assert len(data) == 2
    names = [s["name"] for s in data]
    assert "DI_Start" in names
    assert "AI_Pressure" in names


def test_import_csv_skips_duplicates():
    client, session = make_client()
    block = _seed_block(session)
    session.add(Signal(gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI"))
    session.commit()

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(CSV_VALID.encode()), "text/csv")},
    )
    assert response.status_code == 201
    data = response.json()
    assert len(data) == 1
    assert data[0]["name"] == "AI_Pressure"


def test_import_csv_skips_invalid_identifiers():
    client, session = make_client()
    block = _seed_block(session)
    csv_with_bad = "Name;SignalType;DataType\n123Bad;DI;BOOL\nDI_Good;DI;BOOL\n"

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(csv_with_bad.encode()), "text/csv")},
    )
    assert response.status_code == 201
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "DI_Good"


def test_import_csv_handles_bom():
    client, session = make_client()
    block = _seed_block(session)
    csv_bom = "\ufeffName;SignalType;DataType\nDI_ValveOpen;DI;BOOL\n"

    response = client.post(
        f"/api/gvl/gvl/{block.id}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(csv_bom.encode("utf-8-sig")), "text/csv")},
    )
    assert response.status_code == 201
    assert response.json()[0]["name"] == "DI_ValveOpen"
```

- [ ] **Step 3: Run to verify failure**

```
python -m pytest plc_tool/tests/test_import.py -v
```
Expected: FAIL — endpoint does not exist

- [ ] **Step 4: Add import endpoint to `gvl.py`**

Add imports at the top of `gvl.py`:
```python
import csv
import io
from fastapi import UploadFile
```

Add endpoint after `batch_create_signals`:
```python
@router.post("/gvl/{gvl_id}/signals/import-csv", response_model=list[SignalOut], status_code=201)
async def import_signals_from_csv(gvl_id: int, file: UploadFile, session: SessionDep):
    _get_block_or_404(gvl_id, session)
    content = await file.read()
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    existing_names = {
        s.name for s in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()
    }
    max_sort = max(
        (s.sort_order for s in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()),
        default=-1,
    )
    records: list[Signal] = []
    seen: set[str] = set()
    for row in reader:
        name = (row.get("Name") or "").strip()
        if not name or name in existing_names or name in seen:
            continue
        if not _IEC_IDENTIFIER.match(name):
            continue
        seen.add(name)
        max_sort += 1
        records.append(Signal(
            gvl_block_id=gvl_id,
            name=name,
            signal_type=(row.get("SignalType") or "DI").strip(),
            plc_data_type=(row.get("DataType") or "BOOL").strip(),
            address=(row.get("Address") or "").strip(),
            description=(row.get("Description") or "").strip(),
            system=(row.get("System") or "").strip(),
            engineering_unit=(row.get("EngineeringUnit") or "").strip(),
            sort_order=max_sort,
        ))
    for r in records:
        session.add(r)
    session.commit()
    for r in records:
        session.refresh(r)
    return [_signal_to_out(r) for r in records]
```

- [ ] **Step 5: Run to verify pass**

```
python -m pytest plc_tool/tests/test_import.py -v
```
Expected: PASS all 4 tests

- [ ] **Step 6: Add import button to `index.html`**

In the signals view toolbar (near the "Paste ST code" button), add:
```html
<input
  type="file"
  id="csv-import-input"
  accept=".csv"
  class="hidden"
  x-on:change="importCSV($event.target.files[0]); $event.target.value = ''"
/>
<button
  type="button"
  x-on:click="document.getElementById('csv-import-input').click()"
  class="rounded-md border border-zinc-200 bg-white px-3 py-2 text-sm text-zinc-700 hover:bg-zinc-50"
>Import CSV</button>
```

- [ ] **Step 7: Add `importCSV` to `gvl_editor.js`**

Add method after `addParsedSignals`:
```javascript
async importCSV(file) {
  if (!this.currentGVL || !file) return;
  const formData = new FormData();
  formData.append("file", file);
  this.saveStatus = "Saving";
  const response = await fetch(`/api/gvl/gvl/${this.currentGVL.id}/signals/import-csv`, {
    method: "POST",
    body: formData,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    this.saveStatus = "Error";
    this.showToast((data.detail || "Import failed"), "error");
    return;
  }
  const imported = await response.json();
  this.signals = [...this.signals, ...imported];
  this.saveStatus = "Saved";
  this.showToast(`Imported ${imported.length} signal${imported.length !== 1 ? "s" : ""}`, "success");
},
```

- [ ] **Step 8: Manual test**

Export a project CSV → edit it → import into a new GVL block → signals appear.

- [ ] **Step 9: Commit**

```
git add plc_tool/backend/routers/gvl.py plc_tool/backend/static/components/gvl_editor.js plc_tool/backend/static/index.html plc_tool/requirements.txt plc_tool/tests/test_import.py
git commit -m "feat: CSV signal import endpoint and UI"
```

---

### Task 11: CODESYS XML GVL export

**Files:**
- Modify: `plc_tool/backend/routers/generate.py`
- Modify: `plc_tool/backend/static/index.html`
- Modify: `plc_tool/backend/static/components/gvl_editor.js`

Produces a `.gvl` XML file that can be imported directly into CODESYS 3.5.

- [ ] **Step 1: Add export endpoint to `generate.py`**

Add after `generate_gvl_block`:
```python
@router.get("/gvl/{gvl_block_id}/export-codesys")
def export_codesys_gvl(gvl_block_id: int, session: SessionDep) -> Response:
    block = _get_block_or_404(gvl_block_id, session)
    signals = session.exec(
        select(Signal)
        .where(Signal.gvl_block_id == gvl_block_id)
        .order_by(Signal.sort_order, Signal.id)
    ).all()
    derived_addresses = _derived_addresses_for_block(gvl_block_id, session)
    lines = ["VAR_GLOBAL"]
    for signal in signals:
        resolved_address = derived_addresses.get(signal.id, signal.address)
        address = f" AT {resolved_address}" if resolved_address else ""
        comment = f" (* {signal.description} *)" if signal.description else ""
        lines.append(f"    {signal.name}{address} : {signal.plc_data_type};{comment}")
    lines.append("END_VAR")
    gvl_text = "\n".join(lines)
    xml_content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<GVL xmlns="http://www.3s-software.com/schemas/CoDeSys-3.5.0.40">\n'
        '  <Declarations><![CDATA['
        + gvl_text
        + ']]></Declarations>\n'
        '</GVL>'
    )
    filename = f"{block.name}.gvl"
    return Response(
        content=xml_content.encode("utf-8"),
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
```

- [ ] **Step 2: Write test**

Add to `test_generate_project.py`:
```python
def test_export_codesys_gvl():
    client, session = make_client()
    project = Project(name="P1")
    session.add(project)
    session.commit()
    session.refresh(project)
    block = GVLBlock(project_id=project.id, name="GVL_IO", gvl_type="IO")
    session.add(block)
    session.commit()
    session.refresh(block)
    session.add(Signal(gvl_block_id=block.id, name="DI_Start", plc_data_type="BOOL", signal_type="DI", address="%IX0.0", description="Start PB"))
    session.commit()

    response = client.get(f"/api/gvl/{block.id}/export-codesys")
    assert response.status_code == 200
    assert "application/xml" in response.headers["content-type"]
    assert "GVL_IO.gvl" in response.headers.get("content-disposition", "")
    body = response.text
    assert "VAR_GLOBAL" in body
    assert "DI_Start" in body
    assert "%IX0.0" in body
    assert "CoDeSys-3.5.0.40" in body
    assert "<![CDATA[" in body
```

- [ ] **Step 3: Run test**

```
python -m pytest plc_tool/tests/test_generate_project.py::test_export_codesys_gvl -v
```
Expected: PASS

- [ ] **Step 4: Add "Export CODESYS" button to `index.html`**

In the signals view toolbar:
```html
<button
  type="button"
  x-on:click="exportCODESYS()"
  class="rounded-md border border-zinc-200 bg-white px-3 py-2 text-sm text-zinc-700 hover:bg-zinc-50"
  x-show="currentGVL"
>Export CODESYS</button>
```

- [ ] **Step 5: Add `exportCODESYS` to `gvl_editor.js`**

```javascript
exportCODESYS() {
  if (!this.currentGVL) return;
  window.location.href = `/api/gvl/${this.currentGVL.id}/export-codesys`;
},
```

- [ ] **Step 6: Commit**

```
git add plc_tool/backend/routers/generate.py plc_tool/backend/static/components/gvl_editor.js plc_tool/backend/static/index.html plc_tool/tests/test_generate_project.py
git commit -m "feat: CODESYS XML GVL export"
```

---

### Task 12: Signal search/filter in table

**Files:**
- Modify: `plc_tool/backend/static/components/gvl_editor.js`
- Modify: `plc_tool/backend/static/index.html`

Client-side filter — no backend changes.

- [ ] **Step 1: Add `signalFilter` state and `filteredSignals()` to `gvl_editor.js`**

Add `signalFilter: ""` to the data properties at the top of `gvlEditor()`.

Add method:
```javascript
filteredSignals() {
  const q = this.signalFilter.trim().toLowerCase();
  if (!q) return this.signals;
  return this.signals.filter((s) =>
    s.name.toLowerCase().includes(q) ||
    s.description.toLowerCase().includes(q) ||
    s.system.toLowerCase().includes(q) ||
    s.signal_type.toLowerCase().includes(q) ||
    s.address.toLowerCase().includes(q)
  );
},
```

- [ ] **Step 2: Add search input to `index.html`**

In the signals view, add search input in the row below the action buttons (near the "X selected" row):
```html
<input
  type="search"
  x-model="signalFilter"
  placeholder="Filter signals..."
  class="rounded-md border border-zinc-300 bg-white px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-zinc-500"
/>
```

- [ ] **Step 3: Update the table `x-for` to use `filteredSignals()`**

Find the `x-for` that iterates signals in the table (something like `x-for="row in signals"`) and change it to `x-for="row in filteredSignals()"`.

Also update the signal count display:
```html
<p class="text-sm text-zinc-500" x-text="filteredSignals().length + ' / ' + signals.length + ' signals'"></p>
```

- [ ] **Step 4: Manual test**

Type "DI" in filter → only DI signals shown. Clear → all signals shown.

- [ ] **Step 5: Commit**

```
git add plc_tool/backend/static/components/gvl_editor.js plc_tool/backend/static/index.html
git commit -m "feat: client-side signal filter in GVL table"
```

---

### Task 13: Hardware utilization summary

**Files:**
- Modify: `plc_tool/backend/static/components/hardware.js`
- Modify: `plc_tool/backend/static/index.html`

Show used/free channel counts per hardware card. `hardwareAssignments` is already loaded in `showHardware()`.

- [ ] **Step 1: Add `cardUsedChannels` to `hardware.js`**

In the `hardware()` component (or wherever hardware state is managed), add:
```javascript
cardUsedChannels(card) {
  return (this.hardwareAssignments || []).filter((a) => a.card_id === card.id).length;
},

cardUtilizationText(card) {
  const used = this.cardUsedChannels(card);
  const total = card.channel_count;
  return `${used}/${total} ch`;
},
```

- [ ] **Step 2: Add utilization display to the hardware card list in `index.html`**

Find where hardware cards are rendered in the hardware table (look for `x-for="card in hardwareCards"`). Add a utilization badge:
```html
<span
  class="rounded px-1.5 py-0.5 text-xs font-medium"
  :class="cardUsedChannels(card) >= card.channel_count ? 'bg-red-100 text-red-700' : cardUsedChannels(card) > 0 ? 'bg-amber-100 text-amber-700' : 'bg-zinc-100 text-zinc-500'"
  x-text="cardUtilizationText(card)"
></span>
```

- [ ] **Step 3: Manual test**

Open hardware view → assign a channel → utilization badge updates (e.g., "1/8 ch"). Fully assigned card shows red badge.

- [ ] **Step 4: Commit**

```
git add plc_tool/backend/static/components/hardware.js plc_tool/backend/static/index.html
git commit -m "feat: hardware card channel utilization summary"
```

---

### Task 14: Naming convention linter (visual warning)

**Files:**
- Modify: `plc_tool/backend/static/components/gvl_editor.js`
- Modify: `plc_tool/backend/static/index.html`

Visual warning (not error) when signal name doesn't follow `DI_`, `DO_`, `AI_`, `AO_` prefix conventions.

- [ ] **Step 1: Add `namingWarning` to `gvl_editor.js`**

```javascript
namingWarning(row) {
  const conventions = { DI: "DI_", DO: "DO_", AI: "AI_", AO: "AO_" };
  const expected = conventions[row.signal_type];
  if (expected && row.name && !row.name.startsWith(expected)) {
    return `Convention: ${row.signal_type} signals should start with "${expected}"`;
  }
  return null;
},
```

- [ ] **Step 2: Show warning in `index.html` signal table**

In the signal row, add a warning icon that appears when `namingWarning(row)` returns a non-null string. Place it next to the name cell:
```html
<template x-if="namingWarning(row)">
  <span
    class="ml-1 cursor-help text-amber-500"
    :title="namingWarning(row)"
  >⚠</span>
</template>
```

- [ ] **Step 3: Manual test**

Create a DI signal named "Valve_Open" (no "DI_" prefix) → amber warning icon appears with tooltip.

- [ ] **Step 4: Commit**

```
git add plc_tool/backend/static/components/gvl_editor.js plc_tool/backend/static/index.html
git commit -m "feat: naming convention linter with visual warning in signal table"
```

---

## Phase 4 — P3 Polish

---

### Task 15: Keyboard shortcuts (Del, Ctrl+D)

**Files:**
- Modify: `plc_tool/backend/static/components/gvl_editor.js`
- Modify: `plc_tool/backend/static/index.html`

- [ ] **Step 1: Add keyboard handler and actions to `gvl_editor.js`**

Add methods:
```javascript
handleKeyDown(event) {
  const tag = (event.target.tagName || "").toUpperCase();
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (event.key === "Delete" && this.selectedSignalIds.length > 0) {
    event.preventDefault();
    this.deleteSelected();
    return;
  }
  if ((event.ctrlKey || event.metaKey) && event.key === "d" && this.selectedSignalIds.length > 0) {
    event.preventDefault();
    this.duplicateSelected();
  }
},

async deleteSelected() {
  const count = this.selectedSignalIds.length;
  if (!confirm(`Delete ${count} signal${count > 1 ? "s" : ""}?`)) return;
  const ids = [...this.selectedSignalIds];
  this.signals = this.signals.filter((s) => !ids.includes(s.id));
  this.selectedSignalIds = [];
  await Promise.all(ids.map((id) => this.api("DELETE", `/api/gvl/signals/${id}`)));
},

async duplicateSelected() {
  if (!this.currentGVL) return;
  const rows = this.sortedSelectedRows();
  const maxSort = this.signals.length > 0 ? Math.max(...this.signals.map((s) => s.sort_order)) : 0;
  const created = [];
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const { id, ...rest } = row;
    const signal = await this.api("POST", `/api/gvl/gvl/${this.currentGVL.id}/signals`, {
      ...rest,
      name: row.name + "_COPY",
      sort_order: maxSort + 1 + i,
    });
    created.push(signal);
  }
  this.signals = [...this.signals, ...created];
},
```

- [ ] **Step 2: Wire keyboard listener in `index.html`**

On the signals `<div>` (the one with `x-data="gvlEditor()"`), add:
```html
<div x-show="view === 'signals'" x-data="gvlEditor()" x-on:keydown.window="handleKeyDown($event)" class="relative min-h-full p-5">
```

- [ ] **Step 3: Manual test**

Select signals with checkboxes → press `Delete` → confirm dialog → signals removed.
Select signals → press `Ctrl+D` → duplicated with `_COPY` suffix added.

- [ ] **Step 4: Commit**

```
git add plc_tool/backend/static/components/gvl_editor.js plc_tool/backend/static/index.html
git commit -m "feat: Del and Ctrl+D keyboard shortcuts for signal table"
```

---

### Task 16: Print CSS for IO test protocol

**Files:**
- Modify: `plc_tool/backend/static/index.html`

Allows `Ctrl+P` / `window.print()` to produce a clean printout of the signal table.

- [ ] **Step 1: Add print styles to `index.html` `<style>` block**

Add inside the `<style>` tag:
```css
@media print {
  aside, header, .no-print { display: none !important; }
  body { overflow: visible !important; }
  main, section { overflow: visible !important; height: auto !important; }
  table { font-size: 9pt; width: 100%; border-collapse: collapse; page-break-inside: auto; }
  thead { display: table-header-group; }
  tr { page-break-inside: avoid; }
  th, td { border: 1px solid #ccc; padding: 2pt 4pt; text-align: left; }
  button, input[type="search"], select { display: none !important; }
  .modbus-panel { display: none !important; }
}
```

- [ ] **Step 2: Add `no-print` class to toolbar elements**

Add `class="no-print"` (or add it to existing class strings) on the action button row in the signals view.

- [ ] **Step 3: Manual test**

Open browser → go to signals view → `Ctrl+P` → preview shows only the table with headers, no sidebar/topbar.

- [ ] **Step 4: Commit**

```
git add plc_tool/backend/static/index.html
git commit -m "feat: print CSS for signal table IO test protocol"
```

---

### Task 17: Modbus register range summary

**Files:**
- Modify: `plc_tool/backend/static/components/gvl_editor.js`
- Modify: `plc_tool/backend/static/index.html`

Simple summary lines above the Modbus table showing range in use per register type.

- [ ] **Step 1: Add `modbusSummary` to `gvl_editor.js`**

```javascript
modbusSummary() {
  const groups = {};
  for (const row of this.modbusRows) {
    if (!groups[row.register_type]) groups[row.register_type] = [];
    groups[row.register_type].push(row.register_address);
  }
  return Object.entries(groups).map(([type, addrs]) => ({
    type,
    min: Math.min(...addrs),
    max: Math.max(...addrs),
    count: addrs.length,
  })).sort((a, b) => a.type.localeCompare(b.type));
},
```

- [ ] **Step 2: Add summary display in `index.html` Modbus panel**

In the Modbus panel section, above the mappings table, add:
```html
<template x-if="modbusSummary().length > 0">
  <div class="mb-2 flex flex-wrap gap-2">
    <template x-for="s in modbusSummary()" :key="s.type">
      <span class="rounded bg-zinc-100 px-2 py-0.5 text-xs text-zinc-600">
        <span x-text="s.type"></span>:
        <span x-text="s.min + '–' + s.max"></span>
        (<span x-text="s.count"></span> regs)
      </span>
    </template>
  </div>
</template>
```

- [ ] **Step 3: Manual test**

Open Modbus panel on a GVL with auto-assigned mappings → summary chips show e.g. `HR: 0–7 (4 regs)`, `IR: 0–3 (4 regs)`.

- [ ] **Step 4: Commit**

```
git add plc_tool/backend/static/components/gvl_editor.js plc_tool/backend/static/index.html
git commit -m "feat: Modbus register range summary in Modbus panel"
```

---

### Task 18: Integration tests (cascade delete, generation, end-to-end)

**Files:**
- Create: `plc_tool/tests/test_integration.py`

These tests exercise multi-step flows that existing unit tests don't cover.

- [ ] **Step 1: Write integration tests**

```python
# plc_tool/tests/test_integration.py
"""End-to-end integration tests covering multi-step workflows."""
from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, ModbusMapping, Project, Signal
from plc_tool.backend.routers import generate, gvl, hardware, modules, projects, reports


def make_full_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)

    def override() -> Generator[Session, None, None]:
        yield session

    app = FastAPI()
    app.dependency_overrides[get_session] = override
    app.include_router(projects.router, prefix="/api/projects")
    app.include_router(gvl.router, prefix="/api/gvl")
    app.include_router(hardware.router, prefix="/api/hardware")
    app.include_router(modules.router, prefix="/api/modules")
    app.include_router(generate.router, prefix="/api")
    app.include_router(reports.router, prefix="/api/reports")
    return TestClient(app), session


def test_cascade_delete_project_removes_all_children():
    client, session = make_full_client()
    # Create project → GVL → signal → hardware card → assignment
    project = client.post("/api/projects", json={"name": "P1"}).json()
    block = client.post(f"/api/gvl/projects/{project['id']}/gvl", json={"name": "GVL_IO", "gvl_type": "IO"}).json()
    signal = client.post(f"/api/gvl/gvl/{block['id']}/signals", json={"name": "DI_Start", "plc_data_type": "BOOL", "signal_type": "DI"}).json()
    card = client.post(f"/api/hardware/gvl/{block['id']}/cards", json={
        "manufacturer": "WAGO", "card_type": "750-430", "slot": 0, "rack": 0, "channel_count": 8, "signal_type": "DI"
    }).json()
    client.post(f"/api/hardware/cards/{card['id']}/assignments", json={"channel_index": 0, "signal_id": signal["id"]})

    # Delete project
    r = client.delete(f"/api/projects/{project['id']}")
    assert r.status_code == 204

    # All children gone
    assert session.exec(select(GVLBlock).where(GVLBlock.project_id == project["id"])).first() is None
    assert session.get(Signal, signal["id"]) is None
    assert session.get(HardwareCard, card["id"]) is None
    assert session.exec(select(ChannelAssignment).where(ChannelAssignment.card_id == card["id"])).first() is None


def test_gvl_codegen_includes_hardware_derived_address():
    client, session = make_full_client()
    project = client.post("/api/projects", json={"name": "P1"}).json()
    block = client.post(f"/api/gvl/projects/{project['id']}/gvl", json={"name": "GVL_IO", "gvl_type": "IO"}).json()
    signal = client.post(f"/api/gvl/gvl/{block['id']}/signals", json={"name": "DI_Start", "plc_data_type": "BOOL", "signal_type": "DI"}).json()
    card = client.post(f"/api/hardware/gvl/{block['id']}/cards", json={
        "manufacturer": "WAGO", "card_type": "750-430", "slot": 0, "rack": 0, "channel_count": 8, "signal_type": "DI"
    }).json()
    client.post(f"/api/hardware/cards/{card['id']}/assignments", json={"channel_index": 0, "signal_id": signal["id"]})

    r = client.post(f"/api/generate/gvl/{block['id']}")
    assert r.status_code == 200
    code = r.json()["code"]
    assert "DI_Start" in code
    assert "%IX" in code


def test_project_codegen_matches_block_codegen():
    client, session = make_full_client()
    project = client.post("/api/projects", json={"name": "P1"}).json()
    block = client.post(f"/api/gvl/projects/{project['id']}/gvl", json={"name": "GVL_IO", "gvl_type": "IO"}).json()
    client.post(f"/api/gvl/gvl/{block['id']}/signals", json={"name": "DI_Start", "plc_data_type": "BOOL", "signal_type": "DI"})

    project_result = client.post(f"/api/projects/{project['id']}/gvl").json()
    block_result = client.post(f"/api/generate/gvl/{block['id']}").json()

    assert len(project_result["blocks"]) == 1
    project_code = project_result["blocks"][0]["code"]
    block_code = block_result["code"]
    assert project_code == block_code


def test_csv_export_import_roundtrip():
    """Export signals as CSV then import them into a new GVL block — names survive."""
    import io

    client, session = make_full_client()
    project = client.post("/api/projects", json={"name": "P1"}).json()
    b1 = client.post(f"/api/gvl/projects/{project['id']}/gvl", json={"name": "GVL_A", "gvl_type": "IO"}).json()
    client.post(f"/api/gvl/gvl/{b1['id']}/signals", json={"name": "DI_Valve", "plc_data_type": "BOOL", "signal_type": "DI"})
    client.post(f"/api/gvl/gvl/{b1['id']}/signals", json={"name": "AI_Flow", "plc_data_type": "REAL", "signal_type": "AI"})

    csv_response = client.get(f"/api/reports/projects/{project['id']}/export-csv")
    assert csv_response.status_code == 200

    b2 = client.post(f"/api/gvl/projects/{project['id']}/gvl", json={"name": "GVL_B", "gvl_type": "IO"}).json()
    import_response = client.post(
        f"/api/gvl/gvl/{b2['id']}/signals/import-csv",
        files={"file": ("signals.csv", io.BytesIO(csv_response.content), "text/csv")},
    )
    assert import_response.status_code == 201
    imported_names = {s["name"] for s in import_response.json()}
    assert "DI_Valve" in imported_names
    assert "AI_Flow" in imported_names
```

- [ ] **Step 2: Run all integration tests**

```
python -m pytest plc_tool/tests/test_integration.py -v
```
Expected: PASS all 4 tests

- [ ] **Step 3: Run full test suite**

```
python -m pytest plc_tool/tests/ -v
```
Expected: all tests pass

- [ ] **Step 4: Commit**

```
git add plc_tool/tests/test_integration.py
git commit -m "test: integration tests for cascade delete, codegen, CSV roundtrip"
```

---

## Self-Review

**Spec coverage:**

| P0 item | Task |
|---------|------|
| Fix stubs (3) | Tasks 1, 2 |
| Delete confirmations | Task 3 |
| Duplicate name detection | Task 4 |
| Address conflict detection | Task 4 |

| P1 item | Task |
|---------|------|
| Error UX + structured errors | Tasks 5, 6 |
| Frontend validation | Task 7 |
| Logging | Task 5 |
| Modbus scale factor in export | Task 8 |
| Remove dead frontend/ dir | Task 9 |

| P2 item | Task |
|---------|------|
| Excel/CSV import | Task 10 |
| CODESYS XML export | Task 11 |
| Signal search/filter | Task 12 |
| Hardware utilization summary | Task 13 |
| Naming convention linter | Task 14 |

| P3 item | Task |
|---------|------|
| Keyboard shortcuts | Task 15 |
| Print CSS | Task 16 |
| Modbus register visual | Task 17 |
| Integration tests | Task 18 |

**Gaps:** Copy signals between GVL blocks already partially implemented via `moveSignalToGVL` in `gvl_editor.js` (line 148) — no new task needed.

**Type consistency:** `_csv_escape` in `reports.py` matches `_csv_cell` logic in `generate.py` — different names but identical behavior. Both are private to their modules. No cross-module confusion.

**Placeholder scan:** None found. All steps contain exact code.
