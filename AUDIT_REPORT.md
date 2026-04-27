# IO-Gen / PLC Tool — Full Audit Report

**Date:** 2026-04-22
**Auditor:** Senior fullstack engineer + UX architect review
**Branch:** `feature/plc-tool-professional-grade`

---

## 1. Project Overview

IO-Gen is a local-first tool for PLC engineers working with WAGO CODESYS systems. It imports IO lists (CSV/Excel), maps columns to signal fields, validates IEC 61131-3 naming/addressing, and generates `VAR_GLOBAL` blocks with Jinja2 templates.

The project has two stacks:

| Layer | Stack | Status |
|-------|-------|--------|
| **Legacy** (root) | Python + Streamlit + pandas + Jinja2 | `app.OBSOLETE.py` — deprecated |
| **New** (`plc_tool/`) | FastAPI + SQLModel/SQLite + Alpine.js + Tailwind CSS | Active development |

**Dependencies:** FastAPI, uvicorn, SQLModel, openpyxl, Jinja2, httpx, python-multipart, Alpine.js, Tailwind CSS (CDN).

**Test suite:** 183 tests, all passing. 119 root-level (domain logic), 64 plc_tool (API/integration).

---

## 2. Top 3 Strong Sides

1. **Domain model is excellent.** Clean dataclass-based models with proper enums, validation rules that reflect real IEC 61131-3 constraints, and well-separated generation profiles. The `models.py` → `rules.py` → `generator.py` pipeline is textbook separation of concerns.

2. **Test coverage is solid and meaningful.** 183 tests cover golden-file outputs, address derivation edge cases, hardware validation, CSV import, ST parsing, Modbus mapping, and full integration flows. Tests are fast (6.7s total) and test real behavior, not implementation details.

3. **Hardware configuration UX is well-designed.** The rack visualization, library-based module selection, channel assignment with derived addresses, and auto-IO-naming (`A01`, `A02`...) are genuinely useful for the target workflow. The three-panel layout (library / rack / assignment) maps well to the physical task.

---

## 3. Top 3 Critical Weaknesses

1. **Two parallel domain models with duplicated logic.** Root-level `models.py` / `hardware_library.py` / `addressing.py` are completely separate from `plc_tool/backend/db_models.py` / `plc_tool/backend/hardware_library.py` / `plc_tool/backend/routers/generate.py`. Address derivation is implemented twice. Hardware definitions exist in two incompatible formats.

2. **No authentication, authorization, or CSRF protection.** The app runs as a local server, but `0.0.0.0` binding (if configured) or shared machines expose full CRUD to anyone on the network. Delete endpoints cascade without confirmation at API level.

3. **Frontend is a single 687-line HTML file with ~2000 lines of JS spread across 6 files, all sharing mutable state through Alpine.js `x-data` scope leaking.** This is fragile — any refactor risks breaking cross-component state references. No build step, no type checking, no frontend tests.

---

## 4. Full Action Plan

### CRITICAL PROBLEMS (fix immediately)

- [ ] **SQL injection in `_ensure_column`** — [database.py:50-55](plc_tool/backend/database.py#L50-L55). `table_name` and `column_name` are interpolated directly into SQL strings via `text(f"PRAGMA table_info({table_name})")` and `text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")`. Currently safe only because all callers use hardcoded strings — but one dynamic caller breaks it. Parameterize or whitelist.

- [ ] **`datetime.utcnow()` deprecated** — [db_models.py:13-14](plc_tool/backend/db_models.py#L13-L14). Causes 82 test warnings. Use `datetime.now(datetime.UTC)` instead. Trivial fix, zero risk.

- [ ] **`auto_assign_addresses` mutable default argument** — [modbus.py:63](plc_tool/backend/modbus.py#L63). `existing: list[ExistingMapping] = []` — classic Python mutable default bug. If someone ever calls without `existing` and the list gets mutated, state leaks between calls. Change to `existing: list[ExistingMapping] | None = None` with `existing = existing or []`.

- [ ] **Operator precedence bug in `infer_category`** — [mapping.py:105-106](mapping.py#L105-L106). `"%I" in address and "." in address` evaluates as `"%I" in (address and "." in address)` due to Python operator precedence. Should be `("%I" in address) and ("." in address)`. Same issue on line 107 for `%Q`. This can misclassify signals.

- [ ] **Cascade delete is N+1 and non-transactional** — [projects.py:63-98](plc_tool/backend/routers/projects.py#L63-L98). Deleting a project issues one SELECT + one DELETE per signal, per card, per assignment, per mapping. For a project with 200 signals and 20 cards, this is 400+ SQL statements. Use bulk `DELETE WHERE ... IN (...)` or `ON DELETE CASCADE` in schema.

- [ ] **17 MB Excel file committed to repo** — `25424-852-61 Internal IO-list.xlsx` (17.5 MB) and `Blad 1.csv` (60 KB) are checked in. Add to `.gitignore`, remove from tracking with `git rm --cached`.

### HIGH PRIORITY (next sprint)

- [ ] **Unify domain models** — Root `models.py` and `plc_tool/backend/db_models.py` define `Signal`, `HardwareCard`, `Project` independently. `addressing.py` vs `generate.py:derive_channel_address` duplicate the same address math. Extract shared domain into a package both layers import from. Eliminate `models.py` Signal being a dataclass while `db_models.py` Signal is SQLModel.

- [ ] **Duplicate `HardwareDefinition` types** — `hardware_library.py` (root) and `plc_tool/backend/hardware_library.py` each define their own `HardwareDefinition` with different fields and serialization. Consolidate to one source.

- [ ] **Duplicate `_cascade_delete_block` function** — Exists identically in both [projects.py:72-98](plc_tool/backend/routers/projects.py#L72-L98) and [gvl.py:220-243](plc_tool/backend/routers/gvl.py#L220-L243). Extract to shared helper.

- [ ] **Duplicate `_csv_cell` / `_csv_escape` functions** — [generate.py:270-273](plc_tool/backend/routers/generate.py#L270-L273) and [reports.py:117-122](plc_tool/backend/routers/reports.py#L117-L122) implement the same CSV escaping. Extract to shared utility.

- [ ] **Duplicate `_signals_for_project`** — Defined in both [gvl.py:155-164](plc_tool/backend/routers/gvl.py#L155-L164) and [reports.py:105-114](plc_tool/backend/routers/reports.py#L105-L114). Same query, same logic.

- [ ] **Duplicate `_get_block_or_404`** — Defined in three routers: gvl.py, hardware.py, generate.py. Extract to shared dependency.

- [ ] **No input length limits on API** — Signal names, descriptions, notes have no max length validation. A malicious or broken client could POST megabyte-length strings. Add `max_length` to Pydantic models.

- [ ] **`Content-Disposition` header injection** — [reports.py:46](plc_tool/backend/routers/reports.py#L46) and [generate.py:256](plc_tool/backend/routers/generate.py#L256) use `filename="{project.name}..."` without sanitizing `project.name`. A name containing `"` or newlines breaks the header. Sanitize or use RFC 5987 encoding.

- [ ] **PLCopenXML export uses custom `_xml_escape` instead of `xml.sax.saxutils.escape`** — [generate.py:260-267](plc_tool/backend/routers/generate.py#L260-L267). Roll your own is risky. Use stdlib's `escape()` which handles all edge cases.

- [ ] **No `requirements.txt` version pinning** — [plc_tool/requirements.txt](plc_tool/requirements.txt) lists bare package names without versions. Builds are non-reproducible. Pin with `pip freeze` or use `pyproject.toml`.

- [ ] **Signal editor table overflows on small screens** — `min-w-[980px]` on the table forces horizontal scroll on anything under 1024px. Touch targets for inline editing are small. Mobile is effectively broken for the signal table.

- [ ] **No loading/error states in the UI** — API failures show a brief toast but the UI continues in stale state. Long operations (CSV import, batch operations) have no spinner or progress indicator. `saveStatus` changes to "Saving"/"Saved" but is only visible in a small text span in the top bar.

- [ ] **Modal dialogs don't trap focus or handle Escape consistently** — Paste ST, Module picker, Generated GVL, and Modbus panel modals are just absolutely-positioned divs. No focus trap, no Escape-to-close on most, no `aria-modal`, no backdrop click-to-close on some.

### MEDIUM PRIORITY (technical debt)

- [ ] **Obsolete files should be removed** — `app.OBSOLETE.py` (40 KB), `run_streamlit.OBSOLETE.py` (2.3 KB), `ui/__init__.py` (empty), `theme.py` (Streamlit-only dark mode). Dead code adding confusion.

- [ ] **Root `plc_tool/run.py` circular import risk** — [plc_tool/run.py](plc_tool/run.py#L1-L10) does `sys.path.insert(0, ...)` then `from run import main`. This imports from root `run.py` only if it exists. Fragile, depends on file naming. Should use explicit package imports.

- [ ] **`__pycache__` directories committed** — `plc_tool/backend/__pycache__/`, `plc_tool/backend/routers/__pycache__/`, `plc_tool/tests/__pycache__/` are tracked. Add `__pycache__/` to `.gitignore` and `git rm -r --cached` them.

- [ ] **`plc_tool/plc_tool.db` committed** — SQLite database file in repo. Add to `.gitignore`.

- [ ] **No type checking** — No `pyproject.toml` with mypy/pyright config. `type: ignore` comments scattered. Add a type checker to CI.

- [ ] **Frontend dark theme is manual CSS override (60+ lines)** — [index.html:29-58](plc_tool/backend/static/index.html#L29-L58). Tailwind's built-in dark mode (`dark:` variants) isn't used because `theme-dark` class is custom. Should use Tailwind's `darkMode: 'class'` with the standard `dark` class.

- [ ] **Alpine.js components share state by scope leaking** — `gvlEditor()`, `hardwarePanel()`, `moduleLibrary()` all reference `this.currentGVL`, `this.signals`, `this.api()` etc. from parent `plcApp()`. This works in Alpine's x-data inheritance but is implicit and fragile. Document or use Alpine stores.

- [ ] **`prompt()` / `confirm()` for user input** — Project creation, renaming, deletion all use `window.prompt()` / `window.confirm()`. These block the thread, can't be styled, and have poor UX. Replace with inline forms or modal dialogs.

- [ ] **No pagination on signal list** — All signals loaded into DOM at once. A project with 500+ signals will be sluggish. Add virtual scrolling or pagination.

- [ ] **Drag-and-drop reorder fires N API calls** — [gvl_editor.js:321-331](plc_tool/backend/static/components/gvl_editor.js#L321-L331). `persistSortOrder()` issues one PUT per signal after every drag. For 200 signals, that's 200 simultaneous PUTs. Add a batch sort endpoint.

- [ ] **GVL generation renders simplified VAR_GLOBAL** — [generate.py:81-88](plc_tool/backend/routers/generate.py#L81-L88). The plc_tool renderer doesn't use the root Jinja2 templates or generation profiles. It produces a flat `VAR_GLOBAL` block without role sections, symbol attributes, or NC/NO comments. The root `generator.py` has richer output. This is a feature regression.

- [ ] **`build.py` vendor downloads use unpinned CDN URLs** — [build.py:17-18](build.py#L17-L18). `alpinejs@3.x.x` and `cdn.tailwindcss.com` resolve to different versions on each build. Pin specific versions.

### LOW PRIORITY / NICE TO HAVE

- [ ] **Add `aria-label` to icon-only buttons** — Sidebar collapse/expand buttons use `v`/`>` text, drag handles use `::`. Screen readers get no context. Add `aria-label`.

- [ ] **Keyboard navigation between table cells** — Tab moves between some fields but not all. Arrow keys don't navigate. For data-heavy PLC signal entry, spreadsheet-like navigation would be valuable.

- [ ] **Undo/redo for signal edits** — Every edit is immediately persisted via PUT. No undo. Consider a local edit buffer with explicit save, or command pattern undo.

- [ ] **Search/filter on hardware panel** — No way to filter signals in the channel assignment dropdowns. With 200+ signals per type, the `<select>` becomes unusable.

- [ ] **Export CSV should offer delimiter choice** — Currently semicolon-delimited. Some tools expect comma. The import also only handles semicolon.

- [ ] **Modbus panel is a sidebar, not responsive** — Fixed 400px width, absolutely positioned. On screens under 1200px it overlaps content.

- [ ] **Naming convention linter only checks prefix** — [gvl_editor.js:70-79](plc_tool/backend/static/components/gvl_editor.js#L70-L79). Only warns if name doesn't start with `DI_`/`DO_`/`AI_`/`AO_`. Real naming policies (max length, character restrictions, area prefixes) aren't enforced.

- [ ] **No offline capability or PWA support** — CDN-loaded Tailwind and Alpine mean the tool requires network access on first load. For industrial environments (often air-gapped), bundle everything locally via the build step.

- [ ] **CODESYS XML export is hand-crafted** — [generate.py:241-257](plc_tool/backend/routers/generate.py#L241-L257). Uses string concatenation rather than `lxml` or `xml.etree`. PLCopenXML schema is complex; this minimal output may not validate against all CODESYS versions.

- [ ] **No project versioning or change history** — Edits are immediately written. No way to see what changed, revert, or compare project states.

### POSITIVE OBSERVATIONS

- **Clean separation between domain logic and UI.** Root-level `models.py` → `mapping.py` → `validation.py` → `rules.py` → `generator.py` → `export.py` is a well-structured pipeline that any PLC engineer can follow.

- **Validation is genuinely useful.** Checks IEC identifier rules, data type compatibility per signal type, address format, duplicate detection — these catch real mistakes before code reaches a PLC.

- **Hardware address derivation is correct and well-tested.** The `addressing.py` module handles WAGO 750 byte/word address spaces correctly with proper tests including multi-card offsets and mixed signal types.

- **Optimistic UI updates with rollback on failure.** The frontend updates state immediately then rolls back on API error. This gives snappy UX while maintaining correctness.

- **Modbus auto-assignment is a real time-saver.** Automatic register allocation with skip-occupied logic, register width awareness, and manual override support is a feature competitors often lack.

- **Generation profiles are composable and extensible.** WAGO Standard / Legacy / Minimal profiles show how the system handles different customer conventions without code changes.

- **Test suite runs in 6.7 seconds.** Fast feedback loop. Tests are behavioral, not tied to implementation.

---

## 5. Recommended Work Order

### Phase 1 — Safety & hygiene (1-2 days)
1. Fix operator precedence bug in `infer_category`
2. Fix `datetime.utcnow()` deprecation
3. Fix mutable default in `auto_assign_addresses`
4. Add `.gitignore` entries and `git rm --cached` for data files, `__pycache__`, and `plc_tool.db`
5. Remove obsolete files (`app.OBSOLETE.py`, `run_streamlit.OBSOLETE.py`, empty `ui/`)
6. Sanitize `Content-Disposition` filenames
7. Pin dependency versions

### Phase 2 — Unify domain models (3-5 days)
1. Extract shared domain package from root models
2. Make `plc_tool` import from shared domain
3. Eliminate duplicate address derivation, hardware definitions, and helper functions
4. Add type checking (mypy or pyright)

### Phase 3 — API robustness (2-3 days)
1. Add input length validation to Pydantic models
2. Replace N+1 cascade deletes with bulk operations or DB-level cascades
3. Add batch sort endpoint
4. Use stdlib `xml.sax.saxutils.escape` for XML

### Phase 4 — Frontend quality (3-5 days)
1. Replace `prompt()`/`confirm()` with proper modals
2. Add loading spinners and error states
3. Fix modal focus trapping and accessibility
4. Add signal list pagination or virtual scrolling
5. Make Modbus panel responsive

### Phase 5 — Long-term (ongoing)
1. Bundle vendor assets for offline/air-gapped use
2. Add project versioning/history
3. Migrate dark theme to Tailwind `dark:` variants
4. Add frontend tests (Playwright or similar)
5. Keyboard-first navigation for signal table
