# PLC Tool Distribution

## Windows build

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe build.py
```

The single executable is written to:

```text
dist\PLCTool.exe
```

To create an installer, install Inno Setup and compile:

```text
installer\windows.iss
```

The installer output is written to:

```text
dist\PLC_Tool_Setup.exe
```

## Run without installer

Copy `dist\PLCTool.exe` to any folder and run it. No Python installation or separate dependencies are required.

The app starts a local web server and opens:

```text
http://localhost:8000
```

The database is stored in the current user's home directory:

```text
~\.plc_tool\plc_tool.db
```

## Mac/Linux build

From the repository root:

```bash
python -m pip install pyinstaller
python build.py
```

The executable is written to:

```text
dist/PLCTool
```

## Notes

- The frontend is copied into the bundled static assets before PyInstaller runs.
- Alpine.js and Tailwind's browser runtime are vendored into `frontend/vendor/` during the build, so the installed app does not need internet access.
- The executable serves only localhost traffic and does not call external APIs.
