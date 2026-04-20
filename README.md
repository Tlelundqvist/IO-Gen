# WAGO CODESYS GVL Generator

Local-first Streamlit application for importing IO lists, validating signals, and generating CODESYS-compatible `VAR_GLOBAL` blocks for WAGO projects.

## Run Locally

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Use `examples/example_io_list.csv` to try the import flow.

## Architecture

- `models.py` contains the signal/project domain model.
- `parser.py` reads CSV and Excel files without assuming fixed column indexes.
- `mapping.py` detects likely source columns and converts rows into `Signal` objects.
- `validation.py` validates names, addresses, duplicates, and category/type combinations.
- `rules.py` converts signals into rule-based declarations.
- `rules.py` returns `GeneratedVariable` and `GeneratedBlock` objects.
- `generator.py` only renders generated blocks through Jinja templates.
- `storage.py` saves projects and mapping presets as local JSON.
- `app.py` is the Streamlit UI only.

## Generation Profiles

The app ships with three profiles:

- `WAGO Standard`: explicit signal-type generation, multi-GVL grouping by default.
- `Legacy Compatible`: preserves useful old-generator conventions where practical.
- `Minimal`: emits compact declarations with fewer helpers.

Profiles control RAW analog variables, `{attribute 'symbol' := 'none'}` for RAW variables, NC/NO comments, sensor fault alarm helpers, physical metadata comments, grouping, and naming patterns.

## Multi-GVL Example

With the example CSV and the WAGO Standard profile, output is grouped by explicit signal type and sectioned by generated variable role:

```pascal
(*
    Generated global variable list
    Block   : GVL_IO_DI
    Profile : WAGO Standard
*)
GVL_IO_DI
VAR_GLOBAL
    // Physical and internal declarations
    MotorRunning                         AT %IX0.0     : BOOL    ; // Motor running feedback Normal state: NO
END_VAR

(*
    Generated global variable list
    Block   : GVL_IO_AI
    Profile : WAGO Standard
*)
GVL_IO_AI
VAR_GLOBAL
    // Analog RAW input declarations
    {attribute 'symbol' := 'none'}
    TankLevel_Raw                        AT %IW0       : INT     ; // Tank level transmitter RAW source
    // Scaled engineering values
    TankLevel_EU                                      : REAL    ; // Tank level transmitter Scaled value [%]
    // Alarm and diagnostic flags
    TankLevel_Fault                                   : BOOL    ; // Sensor fault alarm Diagnostic alarm
END_VAR
```

## Real-World PLC Backlog

The next industrial workflow improvements should be implemented as explicit configuration, not hidden guessing:

- IO module/channel maps for WAGO 750/753 slices and PFC controllers.
- Retain/persistent variable sections and boot initialization policy.
- Safety-related signal marking without generating unsafe safety logic.
- Alarm severity, acknowledgement, debounce, delay-on/off, and inhibit metadata.
- Analog scaling ranges, raw limits, clamp behavior, sensor break behavior, and unit validation.
- Structured import/export for CODESYS XML or PLCopen XML when project integration needs more than pasteable ST.
- Address reservation and overlap checks by byte/word/bit, not only duplicate text matching.
- Naming policy enforcement for site standards, for example `x`, `w`, `r`, or area prefixes.

## Packaging Later

For a first Windows executable pass on a machine with Python installed:

```bash
pip install pyinstaller
pyinstaller --noconfirm --onefile --add-data "templates;templates" app.py
```

For users without Python installed:

1. Build the executable on a Windows build machine.
2. Copy `dist\app.exe` to the target PC.
3. Add a small `Start WAGO GVL Generator.bat` next to it:

```bat
@echo off
app.exe
```

For a polished deployment, use a packaging wrapper such as Inno Setup to install the executable and create a Start Menu shortcut.
