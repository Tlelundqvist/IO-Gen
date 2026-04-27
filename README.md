# IO-Gen

Aktiv app ligger i `plc_tool/`.

Gammal Streamlit-stack och annat legacy-innehåll har flyttats till `DISABLED_legacy_streamlit_stack/` för att göra repot tydligare och minska risken att gamla filer används av misstag.

## Starta aktiv app

Windows:

```bat
Start PLC Tool.bat
```

Manuellt:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r plc_tool/requirements.txt
python -m uvicorn plc_tool.backend.main:app --host 127.0.0.1 --port 8000
```

Öppna sedan `http://127.0.0.1:8000`.

## Frontend-assets offline

Aktiva frontend-assets är nu lokalt bundlade:

- `plc_tool/backend/static/vendor/alpine.min.js`
- `plc_tool/backend/static/vendor/tailwind.css`

Validera att appen är offline-safe:

```bash
python build.py --offline-only
```

Bygg om den kompilerade Tailwind-CSS:en:

```bash
npm install
python build.py --build-css
```

Det steget synkar också en pinnad lokal `alpine.min.js` till `vendor/`.

## Tester

Kör den aktiva Python-sviten:

```bash
python -m pytest --ignore=plc_tool/tests/test_vacon_export_file.py
```

Kör browser/E2E separat:

```bash
python -m pytest plc_tool/tests/e2e -q
```

## Aktiv struktur

- `plc_tool/backend/` - FastAPI-backend
- `plc_tool/backend/static/` - frontend
- `plc_tool/tests/` - aktiva tester
- `Start PLC Tool.bat` - enkel start för lokal körning

## Legacy

Filerna i `DISABLED_legacy_streamlit_stack/` är medvetet arkiverade och ska inte användas för ny utveckling utan uttryckligt beslut.
