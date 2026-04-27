# IO-Gen — Åtgärdsplan

**Skapad:** 2026-04-23
**Baserad på:** Användarens önskemål + `AUDIT_REPORT.md` (2026-04-22) + kodgenomgång
**Syfte:** Körbar plan för Claude Code eller Codex. Varje uppgift är en självständig prompt — kopiera blocket mellan `--- PROMPT START ---` och `--- PROMPT END ---` och klistra in i din agent.

## Hur planen är ordnad

Faserna är ordnade efter värde och beroenden — gör dem i ordning om möjligt.

- **Fas 0 — Kritiska buggar.** Snabba fixar för säkerhet/korrekthet som inte påverkar beteende. Gör först, varje punkt är <1 timme.
- **Fas 1 — Funktionella önskemål (dina prioriteringar).** Adress-buggen, eliminera dubbel-inmatning, GVL rename/delete, fill-down. Detta är där appen blir användbar.
- **Fas 2 — Intuitivitet & UX.** Modaler, loading-states, keyboard, responsivitet. Planerat så att det kan göras efter Fas 1 utan konflikt.
- **Fas 3 — Unifiera domänmodeller.** Eliminera dubblering mellan root och `plc_tool/`. Större refaktor.
- **Fas 4 — API-robusthet & hygien.** Resten av audit-rapportens Fas 3-5.

Varje uppgift har: **Mål**, **Filer**, **Acceptanskriterier**, **Tester**, och en färdig prompt.

Kör alltid testsviten efter varje uppgift: `cd plc_tool && pytest` (ska vara gröna innan commit).

---

## FAS 0 — Kritiska buggar

### 0.1 — Operator-precedens-bug i `infer_category`

**Mål:** Rätta till felaktig kategori-inferens för I/Q-signaler.
**Filer:** `mapping.py:105-107`
**Acceptanskriterier:**
- `"%I" in address and "." in address` ska grupperas med parenteser.
- Befintliga tester passerar, nya tester täcker bugg-scenariot (adresser med/utan punkt).

```
--- PROMPT START ---
Titta på filen mapping.py rad 105-107 i IO-Gen-repot. Funktionen infer_category har en operator-precedens-bugg: uttrycket "%I" in address and "." in address tolkas av Python som "%I" in (address and "." in address) — inte som väntat.

Fixa så båda kontrollerna blir explicit parentessatta: ("%I" in address) and ("." in address). Gör samma fix för %Q på rad 107.

Lägg till ett pytest-test i tests/test_mapping.py som verifierar att en adress som "%IX0.0" klassificeras som bit-input och "%IW0" som word-input (utan punkt). Kör hela testsviten och bekräfta att inget gick sönder: pytest.
--- PROMPT END ---
```

### 0.2 — `datetime.utcnow()` deprecated

**Mål:** Tysta 82 deprecation-varningar.
**Filer:** `plc_tool/backend/db_models.py:13-14` (sök efter fler förekomster med `grep -rn "utcnow" plc_tool/`)

```
--- PROMPT START ---
I plc_tool/backend/db_models.py används datetime.utcnow() som default_factory. Detta är deprecated i Python 3.12+ och ger 82 varningar i testsviten.

Byt till datetime.now(datetime.UTC). Sök igenom hela plc_tool/-mappen med grep -rn "utcnow" och byt varje förekomst. Kör pytest och verifiera att antalet varningar sjunker till noll (eller åtminstone att deprecation-varningarna är borta).
--- PROMPT END ---
```

### 0.3 — Mutable default argument i `auto_assign_addresses`

**Mål:** Eliminera klassisk Python-fälla.
**Filer:** `plc_tool/backend/modbus.py:63`

```
--- PROMPT START ---
I plc_tool/backend/modbus.py rad 63 har funktionen auto_assign_addresses ett mutable default-argument: existing: list[ExistingMapping] = [].

Ändra signaturen till existing: list[ExistingMapping] | None = None och lägg till existing = existing or [] överst i funktionen. Lägg till ett test som anropar funktionen två gånger utan existing-argument och verifierar att andra anropet inte påverkas av första anropets tillägg. Kör pytest.
--- PROMPT END ---
```

### 0.4 — SQL-injektionsrisk i `_ensure_column`

**Mål:** Stäng parameter-interpolation i PRAGMA / ALTER TABLE.
**Filer:** `plc_tool/backend/database.py:50-55`

```
--- PROMPT START ---
I plc_tool/backend/database.py rad 50-55 interpolerar _ensure_column table_name och column_name direkt i SQL-strängar via text(f"PRAGMA table_info({table_name})") och text(f"ALTER TABLE {table_name} ADD COLUMN ..."). Det är OK idag eftersom alla anropare skickar hårdkodade strängar, men risken är latent.

Inför en whitelist av tillåtna tabell- och kolumnnamn överst i funktionen (en set per kategori), och kasta ValueError om input inte finns i whitelistan. Validera även att column_name matchar [A-Za-z_][A-Za-z0-9_]* med regex. Lägg till tester som verifierar att icke-whitelisted namn kastar ValueError. Kör pytest.
--- PROMPT END ---
```

### 0.5 — Filsystem-hygien (`.gitignore` + borttagning)

**Mål:** Ta bort committed artefakter och förhindra återkomst.
**Filer:** `.gitignore`, `25424-852-61 Internal IO-list.xlsx`, `Blad 1.csv`, `plc_tool/plc_tool.db`, alla `__pycache__/`, `*.OBSOLETE.py`

```
--- PROMPT START ---
Repot har flera committed artefakter som inte borde vara i versionskontroll:
- 25424-852-61 Internal IO-list.xlsx (17.5 MB)
- Blad 1.csv (60 KB)
- plc_tool/plc_tool.db (SQLite-databas)
- __pycache__/-mappar i plc_tool/backend/, plc_tool/backend/routers/, plc_tool/tests/
- app.OBSOLETE.py, run_streamlit.OBSOLETE.py (40 KB + 2.3 KB legacy Streamlit-kod)
- ui/ (tom mapp)
- theme.py (Streamlit-only)

Lägg till relevanta rader i .gitignore (*.xlsx data-filer i rot, *.db, __pycache__/, *.OBSOLETE.py). Kör git rm --cached <fil> för varje redan spårad fil, utan --rm så att filen finns kvar lokalt om jag behöver den. Ta BORT helt: app.OBSOLETE.py, run_streamlit.OBSOLETE.py, ui/-mappen, theme.py. Commit:a med meddelande "chore: ignore data files, caches, and remove obsolete Streamlit code".
--- PROMPT END ---
```

### 0.6 — Content-Disposition header-injektion

**Mål:** Sanitera filnamn i export-endpoints.
**Filer:** `plc_tool/backend/routers/reports.py:46`, `plc_tool/backend/routers/generate.py:256`

```
--- PROMPT START ---
I plc_tool/backend/routers/reports.py rad 46 och plc_tool/backend/routers/generate.py rad 256 används filename="{project.name}..." i Content-Disposition utan sanering. Ett projektnamn med " eller newline bryter headern och kan utnyttjas.

Extrahera till en shared helper i plc_tool/backend/utils/http.py som tar project.name och returnerar en korrekt RFC 5987-enkodad Content-Disposition-string. Använd stdlib urllib.parse.quote för filename*= och en sanerad ASCII-fallback för filename=. Uppdatera båda ställena att använda hjälparen. Lägg till tester för projekt med specialtecken (åäö, citattecken, nyrader). Kör pytest.
--- PROMPT END ---
```

### 0.7 — Använd `xml.sax.saxutils.escape` i XML-export

**Mål:** Ersätt hemmabyggd `_xml_escape` med stdlib.
**Filer:** `plc_tool/backend/routers/generate.py:260-267`

```
--- PROMPT START ---
I plc_tool/backend/routers/generate.py rad 260-267 finns en hemmabyggd _xml_escape. Ersätt den med stdlib xml.sax.saxutils.escape (för text) och xml.sax.saxutils.quoteattr (för attribut-värden). Ta bort _xml_escape helt. Kör pytest och verifiera att PLCopenXML-exportens golden-filer fortfarande matchar — uppdatera dem bara om output förändrats på korrekt sätt (inte på grund av regression).
--- PROMPT END ---
```

### 0.8 — Pinna beroenden

**Mål:** Reproducerbara builds.
**Filer:** `plc_tool/requirements.txt`, `build.py:17-18`

```
--- PROMPT START ---
plc_tool/requirements.txt listar paket utan versioner ("fastapi", "uvicorn"...). Kör pip freeze i en frisk venv (efter pip install -r requirements.txt) och skriv över filen med exakta versioner (fastapi==0.115.x etc.).

Öppna även build.py rad 17-18 där alpinejs@3.x.x och cdn.tailwindcss.com används. Byt till specifika versioner (alpinejs@3.14.1, tailwindcss 3.4.x från en specifik CDN-URL, INTE @latest eller @3.x.x).

Kör en ren installation i ny venv och pytest för att bekräfta att allt fortfarande fungerar.
--- PROMPT END ---
```

---

## FAS 1 — Dina funktionella önskemål

### 1.1 — Korrigera IO-adressering + stöd för manuell override

Detta är den viktigaste fixen. Adresserna appen räknar ut stämmer inte med användarens PLC-konfiguration. Nuvarande logik (se `addressing.py:75-125` och `plc_tool/backend/routers/generate.py:133-159`) antar **alltid startadress 0** för första kortet av varje signaltyp och räknar offset sekventiellt per kort.

Det finns två parallella problem:
1. Antagandet om startadress 0 är inte alltid rätt — WAGO-controllers kan ha andra start-offsets (t.ex. `750-8100`-serien, eller om en buss-kopplare inte börjar på 0).
2. Även när formeln stämmer i allmänhet, ska användaren alltid kunna skriva över enskilda adresser manuellt utan att beräkningen tvingar tillbaka dem.

**Mål:**
- Startadress per signaltyp (`%I`, `%Q`, `%IW`, `%QW`) blir konfigurerbar per projekt.
- Möjlighet att sätta manuell `address` på en signal som "låst" — den återberäknas inte automatiskt vid kortändring.
- UI visar tydligt om adressen är härledd (grå) eller manuellt satt (markerad).

**Filer:**
- `addressing.py` (root)
- `plc_tool/backend/routers/generate.py:109-159`
- `plc_tool/backend/db_models.py` (lägg till fält `Project.address_start_*` och `Signal.address_locked`)
- `plc_tool/backend/routers/projects.py` (nya fält på project settings)
- `plc_tool/backend/routers/hardware.py:310-364` (respektera `address_locked`)
- `plc_tool/backend/static/components/gvl_editor.js` (visa lås-indikator, lås-toggle)
- `plc_tool/backend/static/components/hardware_panel.js`

**Acceptanskriterier:**
- Nytt projekt har defaults: `di_start=0, do_start=0, ai_start=0, ao_start=0` (bakåtkompatibelt).
- Projektinställningar har ett nytt UI-sektion "Adresseringsstart" där användaren kan sätta per-typ-startadress.
- En signal med `address_locked=true` ändras ALDRIG av automatiska derivatoner (varken vid kortrearrangemang eller kanaltilldelning).
- UI visar lås-ikon (🔒 eller liknande) på signaler med manuell adress; klick togglar lås.
- Tester täcker: (a) icke-noll startadress, (b) låst signal behåller sin adress vid kort-reshuffle, (c) olåst signal räknas om.

```
--- PROMPT START ---
Kontext: Appens IO-adressderivering i addressing.py och plc_tool/backend/routers/generate.py antar alltid startadress 0 för första kortet av varje signaltyp. Detta stämmer inte för alla WAGO-konfigurationer. Dessutom saknas möjligheten att låsa en manuellt satt adress mot återberäkning.

Steg 1 (databas-schema):
Lägg till nya fält på Project-modellen i plc_tool/backend/db_models.py:
  - di_address_start: int = 0
  - do_address_start: int = 0
  - ai_address_start: int = 0
  - ao_address_start: int = 0
Lägg till på Signal-modellen:
  - address_locked: bool = False
Uppdatera plc_tool/backend/database.py _ensure_column-anropen för att lägga till dessa fält på befintliga databaser (använd whitelistan från Fas 0.4).

Steg 2 (adress-logik):
Uppdatera derive_channel_address i plc_tool/backend/routers/generate.py:133 så att den tar med project.*_address_start som offset ovanpå korttypens ackumulerade width. Samma uppdatering i root addressing.py:75-125. Dokumentera med en docstring att formeln nu är: address_start + sum(föregående korts_width) + kanal_index.

Steg 3 (respektera lås):
I plc_tool/backend/routers/hardware.py runt rad 359-364 där Signal.address sätts via derive_channel_address: lägg till if not signal.address_locked innan skrivning. Signaler med address_locked behåller sitt värde oavsett kanaltilldelning.

Lägg till en ny endpoint PATCH /gvl/signals/{signal_id}/lock-address som togglar address_locked. När en användare manuellt PUT:ar en ny address via /gvl/signals/{signal_id}, sätt address_locked automatiskt till true.

Steg 4 (API för projektinställningar):
Utöka PUT /projects/{project_id} i projects.py så att de fyra *_address_start-fälten kan uppdateras. Validera att de är icke-negativa integers.

Steg 5 (Frontend):
a) I plc_tool/backend/static/index.html, lägg till en "Adresseringsstart"-sektion i project settings-modalen med fyra number-inputs (DI, DO, AI, AO). Bind till det nya API:et.
b) I gvl_editor.js: rendera en 🔒-ikon bredvid adress-cellen om signal.address_locked är true. Klick togglar lås via PATCH-endpoint. När användaren editerar adress-cellen manuellt, sätt address_locked=true implicit i backend.
c) Gör det visuellt tydligt: olåst adress = grå text (härledd), låst adress = normal svart text med lås-ikon.

Steg 6 (Tester):
- test_addressing.py: Verifiera att icke-noll startadress ger förväntade %IX/%QX/%IW/%QW-strängar för DI/DO/AI/AO.
- test_hardware_router.py: När en kanal tilldelas en signal med address_locked=true, verifiera att signal.address inte skrivs över.
- test_projects.py: PUT med *_address_start-fält uppdaterar och persisterar korrekt.
- Golden-file-uppdateringar om GVL-output ändras för projekt med icke-noll start.

Kör hela testsviten (pytest) och bekräfta gröna tester. Rapportera vilka golden files som uppdaterats och varför.

VIKTIGT: Om du är osäker på den exakta WAGO-adressformeln för användarens specifika PLC-konfiguration, fråga användaren om en referensbild eller CODESYS-export med korrekt adressering INNAN du skriver tester. Formeln måste matcha den verkliga PLC:n, annars är hela fixen värdelös.
--- PROMPT END ---
```

### 1.2 — Eliminera dubbel-inmatning mellan GVL och hardware

Idag är `Signal`, `HardwareCard` och `ChannelAssignment` tre separata entiteter (se `plc_tool/backend/db_models.py:25-107`). För att koppla en signal till en kanal måste användaren skapa signalen i GVL-editorn och sedan manuellt tilldela den till en kanal i hardware-panelen. Ingen automatisk länkning finns.

**Mål:** När användaren skapar en kanaltilldelning ska en matchande signal auto-genereras (med föreslaget namn, typ och adress) — och vice versa, skapande av signal ska kunna ske direkt från hardware-panelen.

**Filer:**
- `plc_tool/backend/routers/hardware.py:310-364`
- `plc_tool/backend/static/components/hardware_panel.js`
- `plc_tool/backend/static/components/gvl_editor.js` (lägg till "+kanal"-knapp nära signal-tabellen)

**Acceptanskriterier:**
- Ny endpoint `POST /cards/{card_id}/assignments` kan ta ett valfritt `signal_id` ELLER `create_signal: true`-flag. Om `create_signal=true` skapas en ny signal med default-namn (t.ex. `DI_<card_slot>_<channel_index>`) och ansluts direkt.
- Hardware-panelen har "Skapa + koppla signal"-knapp per ledig kanal.
- Signal-editorn har "Koppla till kanal..."-knapp per signal utan tilldelning.
- Borttagning av signal som är kopplad till en kanal frågar: "Ta bort även kanaltilldelningen?" (eller rensar den automatiskt — diskutera med användaren).

```
--- PROMPT START ---
Kontext: I plc_tool/backend/db_models.py finns tre separata entiteter: Signal, HardwareCard, ChannelAssignment. Idag måste användaren skapa signal i GVL-editorn och sen separat koppla den till en kanal via hardware-panelen. Dubbel-inmatning. Vi vill automatisera detta.

Steg 1 (Backend - auto-skapa signal från kanal):
Utöka POST /cards/{card_id}/assignments i plc_tool/backend/routers/hardware.py:310. Request-body ska kunna se ut på två sätt:
  a) {"signal_id": 123, "channel_index": 0} - befintligt beteende, använd befintlig signal
  b) {"create_signal": true, "channel_index": 0, "signal_name": "DI_A01_00"} - skapa ny signal och koppla
När create_signal=true:
  - Generera default-namn om signal_name saknas: använd card.slot_name eller "SLOT" + card.slot_index + "_" + channel_index, prefix per signal_type (DI_/DO_/AI_/AO_)
  - Skapa Signal-raden med rätt signal_type, datatyp härledd från card (BOOL för digital, INT/REAL för analog)
  - Skapa ChannelAssignment som länkar dem
  - Kör derive_channel_address för att sätta signal.address
Allt i en SQLModel-transaktion.

Steg 2 (Backend - skapa kanaltilldelning från signal):
Utöka POST /gvl/{gvl_id}/signals i plc_tool/backend/routers/gvl.py:319. Nytt valfritt fält i request-body: attach_to_card_id + attach_to_channel_index. Om båda finns, skapa ChannelAssignment och sätt address samtidigt som signalen skapas.

Steg 3 (Frontend - hardware-panel):
I plc_tool/backend/static/components/hardware_panel.js, i UI:t där lediga kanaler listas, lägg till en knapp "+ Skapa signal" per kanal (inte bara "Välj befintlig"). Knappen anropar nya create_signal-flödet och visar resulterande signal i raden. Namnet ska vara pre-fylld men editerbart inline innan submit.

Steg 4 (Frontend - signal-editor):
I gvl_editor.js, för rader utan kanalkoppling: visa en "🔗 Koppla" i addresskolumnen som öppnar en quick-picker-modal med lediga kanaler för projektets kort. Klick kopplar.

Steg 5 (Cascade vid borttagning):
När en signal tas bort (DELETE /gvl/signals/{signal_id}), rensa även ev. ChannelAssignment automatiskt (utan att fråga). När en kanaltilldelning tas bort, behåll signalen (med tom address) men nollställ card_id/channel-fält.

Steg 6 (Tester):
- test_hardware_router.py: Create_signal=true skapar både Signal och ChannelAssignment atomärt, med rätt default-namn.
- test_gvl_router.py: attach_to_card_id i POST signal skapar både Signal och Assignment.
- test_hardware_router.py: DELETE signal rensar även Assignment; DELETE assignment rensar inte signal.

Kör pytest. Frontend-flödet verifieras manuellt efter backend är klar.
--- PROMPT END ---
```

### 1.3 — GVL rename och delete i UI

**Observation:** Backend-endpoints finns redan (`PUT /gvl/{gvl_id}` och `DELETE /gvl/{gvl_id}` i `gvl.py:274,289`). Det som saknas är UI-knappar i frontend.

**Mål:** Gör befintlig funktionalitet synlig i UI:t.

**Filer:**
- `plc_tool/backend/static/index.html` (GVL-väljare/topbar)
- `plc_tool/backend/static/components/gvl_editor.js`

**Acceptanskriterier:**
- Bredvid GVL-namnet i header finns en pennknapp (rename) och en sopkorgknapp (delete).
- Rename öppnar en liten inline-form (INTE `window.prompt()`) som validerar mot IEC 61131-3-regler (börjar med bokstav, alfanumeriskt + underscore).
- Delete öppnar en bekräftelsedialog som visar "Detta raderar X signaler, Y kort och Z kanaltilldelningar". Kräver att man skriver in GVL-namnet för att bekräfta (om >50 signaler) — annars bara en vanlig bekräftelse.

```
--- PROMPT START ---
Kontext: I plc_tool/backend/routers/gvl.py:274 och :289 finns redan PUT och DELETE för GVL-block. Men frontend saknar UI för att byta namn eller ta bort ett GVL-block. Detta måste fixas.

Steg 1 (UI - header):
I plc_tool/backend/static/index.html, leta upp området där aktivt GVL-blocks namn visas (förmodligen i en h1 eller topbar). Lägg till två ikonknappar:
  - Pennikon (redigera/rename)
  - Sopkorgikon (ta bort)
Använd Heroicons eller enkla SVG inline. Storlek: h-5 w-5, färg: text-gray-500 hover:text-primary.

Steg 2 (Rename-flöde):
Klick på pennikon visar en inline-input som ersätter GVL-namnet i headern. Förifylld med nuvarande namn, auto-fokus, Enter sparar, Escape avbryter. Validera mot IEC-regel: ^[A-Za-z_][A-Za-z0-9_]*$ och max 64 tecken. Visa fel inline om ogiltigt. Anropa PUT /gvl/{gvl_id} med {"name": nytt_namn}.

ERSÄTT INTE med window.prompt() - använd alltid en proper inline-form eller modal.

Steg 3 (Delete-flöde):
Klick på sopkorgikon öppnar en modal som:
  a) Läser ut counts via ett snabbt GET /gvl/{gvl_id}/stats (skapa denna endpoint - returnerar signal_count, card_count, assignment_count)
  b) Visar text: "Detta tar bort GVL-blocket 'X' inklusive N signaler, M kort och K kanaltilldelningar. Kan inte ångras."
  c) Om signal_count > 50, kräv att användaren skriver in GVL-namnet i en textruta som bekräftelse innan Ta bort-knappen blir aktiv.
  d) Om signal_count ≤ 50, bara två knappar: Avbryt (grå) och Ta bort (röd).
Efter lyckad DELETE, navigera till första kvarvarande GVL-block eller visa tom-state om inget finns.

Steg 4 (Modal-komponent):
Om det inte redan finns en återanvändbar modal-komponent i static/-strukturen: skapa en minimal wrapper i static/components/modal.js. Den ska:
  - Rendera via Alpine.js x-show
  - Stänga vid Escape, backdrop-klick, och eksplicit X-knapp
  - Fånga fokus (focus-trap) när öppen
  - Ha aria-modal="true" och aria-labelledby kopplad till titel
Använd denna för delete-confirm. Bra för Fas 2 också.

Steg 5 (Tester):
- test_gvl_router.py: Lägg till test för ny GET /gvl/{gvl_id}/stats.
- Manuell verifiering av rename-validering och delete-confirmation i browsern.

Kör pytest.
--- PROMPT END ---
```

### 1.4 — Fill-down (drag-to-fill som Excel)

**Mål:** Snabb massändring av celler i signal-tabellen med mus-drag eller tangentbord.

**Beteende:**
- Hover över en cell visar ett litet blått handtag i nedre högra hörnet (som i Excel).
- Drag handtag nedåt → efterföljande celler fylls.
- Default: auto-inkrement av numeriska suffix (`DI_01` → `DI_02`, `DI_03`...).
- Håll `Ctrl` (Windows/Linux) eller `Cmd` (Mac) under drag → kopiera exakt samma värde.
- Range-markering: klicka cell A, håll Shift och klicka cell B — markerar hela sträckan. `Ctrl+D` fyller nedåt från översta markerade cellen.
- Fungerar för alla editerbara kolumner: name, description, datatype, scaling_min/max, notes, etc.
- Fungerar INTE för adresser (de är härledda/låsta separat).

**Filer:**
- `plc_tool/backend/static/components/gvl_editor.js`
- `plc_tool/backend/static/utils/fill_down.js` (ny — håll logiken separat)
- `plc_tool/backend/static/index.html` (CSS för handtaget)

**Acceptanskriterier:**
- Fill-handtag syns bara på markerad cell.
- Auto-inkrement fungerar för: `DI_01`, `DI_099`, `PUMP_A_01`, `SIGNAL_42`. Ej för rent numeriska strängar utan kontext (sätts då som kopia).
- Ctrl+drag kopierar utan inkrement.
- Ctrl+D från tangentbord fyller nedåt från första till sista markerade cellen i en kolumn.
- Batch-uppdatering: endast en PUT per ändrad cell (INTE N simultana). Använd befintlig `/gvl/signals/batch` eller skapa en. Max 200ms debouce efter släpp.
- Inga JS-errors, optimistic UI med rollback vid 4xx/5xx (som övrig editor redan gör).

```
--- PROMPT START ---
Kontext: Signal-tabellen i plc_tool/backend/static/components/gvl_editor.js tillåter inline-editering av celler en i taget. Användaren vill ha Excel-liknande fill-down: drag-handtag i cellhörn som fyller celler under, med auto-inkrement av numeriska suffix, Ctrl för ren kopia, Ctrl+D som tangentbordsgenväg.

Steg 1 (Modul för fill-down-logik):
Skapa plc_tool/backend/static/utils/fill_down.js som exporterar:
  - parseSuffix(value: string) -> {prefix: string, number: number, padding: number} | null
    Matchar t.ex. "DI_01" -> {prefix: "DI_", number: 1, padding: 2}, "PUMP_A_99" -> {prefix: "PUMP_A_", number: 99, padding: 2}. Padding är antal siffror för leading zero-pad. Returnerar null om strängen saknar trailing number.
  - incrementValue(value: string, offset: number, mode: 'increment'|'copy') -> string
    Om mode='copy' returnera value oförändrat. Om mode='increment' och parseSuffix matchar, öka numret med offset och pad:a tillbaka.
  - generateFillRange(sourceValue: string, count: number, mode: 'increment'|'copy') -> string[]
Skriv unit-tester för dessa i plc_tool/tests/frontend/test_fill_down.spec.js (om Jest/Vitest finns; annars som plain JS i en testfil som kan köras via node).

Steg 2 (Markering & handtag):
I gvl_editor.js, lägg till state: selectedCells: [{rowIndex, column}]. Cellen som är aktivt editerad blir "markerad". Rendera ett CSS-handtag (5x5px blå fyrkant) i nedre högra hörnet av markerad cell via ::after eller en absolut-positionerad div. CSS i index.html eller via klass .cell-fill-handle.

Steg 3 (Drag-interaktion):
Mousedown på handtaget startar drag. Under drag, beräkna vilken rad musen är över och highlighta range från ursprungscell till hover-cell med en blå outline. Mouseup:
  - Hämta sourceValue från ursprungscell.
  - Bestäm mode: event.ctrlKey || event.metaKey ? 'copy' : 'increment'.
  - Anropa generateFillRange för att få målvärden.
  - Uppdatera lokal signals-state optimistiskt.
  - Skicka batch-PUT till nya/befintliga /gvl/{gvl_id}/signals/batch. Om endpointen inte accepterar cellnivå-ändringar, utöka den till att ta en lista av {signal_id, field, value}.
  - Rollback local state om request fails (visa toast).

Steg 4 (Range-selection + Ctrl+D):
Shift+klick på andra cell i samma kolumn markerar range. Ctrl+D (keydown-listener när range är markerat) fyller samtliga celler i range med värdet från översta cellen, använder mode='copy'. Om bara en cell är markerad och Ctrl+D trycks, ignorera (kräv range).

Steg 5 (Vilka kolumner):
Aktivera fill-handle bara för textbara/numeriska kolumner: name, description, datatype, initial_value, scaling_min, scaling_max, unit, notes, device_tag. Adress-kolumnen och härledda kolumner exkluderas.

Steg 6 (Backend):
Kontrollera att POST /gvl/{gvl_id}/signals/batch i gvl.py kan uppdatera befintliga signaler (inte bara skapa nya). Om den bara skapar: lägg till PUT /gvl/{gvl_id}/signals/batch som tar [{signal_id, field, value}, ...] och bulk-uppdaterar i en transaktion. Max 500 items per request.

Steg 7 (Tester):
- Unit-tester för parseSuffix och generateFillRange.
- pytest för nya batch-update-endpoint.
- Manuell verifiering i browsern.

Kör pytest.
--- PROMPT END ---
```

---

## FAS 2 — Intuitivitet och UX

### 2.1 — Ersätt `window.prompt()` och `window.confirm()` med modala dialoger

**Filer:** Alla frontendkomponenter där `prompt`/`confirm` används (sök med `grep -rn "window.prompt\|window.confirm\|prompt(\|confirm(" plc_tool/backend/static/`).

```
--- PROMPT START ---
Alla förekomster av window.prompt() och window.confirm() i plc_tool/backend/static/ (sök med grep -rn "prompt(\|confirm(" plc_tool/backend/static/components/) måste ersättas med modala dialoger.

Använd modal-komponenten från Fas 1.3 (static/components/modal.js) som bas. Skapa två specialiseringar:
  - promptModal({title, message, defaultValue, validate: (v) => string|null, onConfirm: (v) => void}) - för text-input
  - confirmModal({title, message, confirmLabel, danger: boolean, onConfirm: () => void}) - för ja/nej

Båda ska:
  - Rendera via Alpine.js
  - Stänga vid Escape
  - Ha auto-focus på relevant element (input för prompt, Cancel-knappen för confirm om danger=true)
  - Ha aria-attribut

Gå igenom varje träff från grep-sökningen och byt ut. Fokusera särskilt på: nytt projekt, rename projekt, ta bort projekt, skapa GVL, skapa kort, ta bort kort.

Manuell verifiering i browsern efter bytet.
--- PROMPT END ---
```

### 2.2 — Loading-states och felhantering

```
--- PROMPT START ---
I frontend (plc_tool/backend/static/) saknas loading-spinners och riktiga felstates. Användaren ser bara en kort toast vid error men UI:t fortsätter i stale state.

Inför ett globalt loading-mönster:
  - Lägg till isLoading: Set<string> i Alpine plcApp(). Komponenter anropar this.startLoading(key) / this.endLoading(key).
  - En global overlay-spinner renderas om isLoading.size > 0 för "blocking"-operationer (CSV-import, batch-generate, delete project).
  - Per-knapp spinner för inline-operationer (save, fetch signals): knappen visar en liten spinner och disable:as.

Inför ett error-banner-system:
  - errorBanner: {message, severity, dismissable}|null i plcApp().
  - Visas överst, röd för error, orange för warning. Auto-stäng efter 5s för success, manuellt dismiss för error.
  - Ersätt de flesta toasts med dessa banner, behåll toast bara för "Saved"-bekräftelser.

Gå igenom alla fetch-anrop i static/components/*.js och static/utils/api.js och lägg till startLoading/endLoading samt try/catch med errorBanner på fail.

Manuell verifiering.
--- PROMPT END ---
```

### 2.3 — Responsiv Modbus-panel och signal-tabell

```
--- PROMPT START ---
Två specifika responsivitetsproblem:

1. Modbus-panelen (plc_tool/backend/static/components/modbus.js) är fix 400px bred, absolut positionerad. Under 1200px viewport överlappar den signal-tabellen.
   Fix: Konvertera till en slide-in drawer som tar hela bredden under 768px, 400px över 768px. Animation: transform translateX. Backdrop under 1024px.

2. Signal-tabellen har min-w-[980px] vilket tvingar horisontell scroll på små skärmar.
   Fix: På skärmar < 1024px, dölja mindre viktiga kolumner (unit, scaling_min/max, notes) bakom en "Visa fler kolumner"-toggle. Huvudkolumnerna (name, type, datatype, address, description) ska alltid visas. Gör tabellen scrollbar horisontellt ändå, men inte så att man måste scrolla bara för att se address.

Testa i browser med DevTools device emulation för iPhone SE (375px), iPad (768px), och desktop.
--- PROMPT END ---
```

### 2.4 — Keyboard-navigation i signal-tabellen

```
--- PROMPT START ---
Signal-tabellen i gvl_editor.js stödjer bara Tab-navigation mellan vissa celler. För en PLC-signal-editor behöver vi spreadsheet-liknande navigation.

Inför följande keyboard-beteenden när en cell är i edit-mode:
  - ArrowDown / Enter: Flytta till samma kolumn, nästa rad. Skapa ny tom signal om sista raden.
  - ArrowUp / Shift+Enter: Samma kolumn, föregående rad.
  - Tab / ArrowRight: Nästa kolumn i samma rad (wrap till nästa rad om sista kolumn).
  - Shift+Tab / ArrowLeft: Föregående kolumn.
  - Escape: Avbryt edit och återställ värdet.

När en cell INTE är i edit-mode (men markerad):
  - Enter eller F2: Gå in i edit-mode.
  - Space: Toggle boolean-fält (t.ex. invert/NC-flagga om sådana finns).
  - Delete: Rensa cellinnehåll (med confirm om fältet har data).

Spara varje förändring via den redan existerande debounced PUT-mekanismen. Ingen separat save-knapp.

Implementera i gvl_editor.js, ev. extrahera till static/utils/keyboard_nav.js.
--- PROMPT END ---
```

### 2.5 — Aria-labels och fokushantering

```
--- PROMPT START ---
Gå igenom plc_tool/backend/static/ och plc_tool/backend/static/components/ och:

1. Lägg till aria-label på alla icon-only knappar (sidebar-collapse "v"/">", drag-handles "::", sorterings-chevrons, pennikon, sopkorg).
2. Se till att alla modaler har role="dialog" aria-modal="true" aria-labelledby="...".
3. Implementera focus-trap i modaler: Tab cyklar bara inom modalens fokuserbara element.
4. Implementera fokusåterställning: när en modal stängs, fokus återgår till elementet som öppnade den.

Testa med tangentbord-only: öppna modal med Enter, navigera med Tab, stäng med Escape. Fokus ska aldrig försvinna "utanför" UI:t.
--- PROMPT END ---
```

### 2.6 — Pagination eller virtuell scroll för stora signal-listor

```
--- PROMPT START ---
Signal-listan i plc_tool/backend/static/components/gvl_editor.js laddar alla signaler i DOM:en. Projekt med 500+ signaler blir sega.

Välj en av två strategier baserat på datan i projektet:
  a) Pagination (enklare): 100 signaler per sida med föregående/nästa + hoppa till sida.
  b) Virtuell scrollning (bättre UX): Rendera bara ~50 DOM-rader och byt content vid scroll. Kräver intersection observer eller ett lightweight bibliotek.

Rekommendation: Börja med pagination eftersom det är enklare och integrerar bra med befintlig sortering/filtering. Lägg till filtering på name/address/signal_type överst — det är ofta mer användbart än scrolling genom 500 rader.

Kör pytest och manuell verifiering med ett projekt med 500+ signaler (använd fixture om ingen finns).
--- PROMPT END ---
```

### 2.7 — Batch-sort endpoint (N+1 fix för drag-reorder)

```
--- PROMPT START ---
I plc_tool/backend/static/components/gvl_editor.js rad 321-331 kallar persistSortOrder() en PUT per signal efter varje drag-reorder. För 200 signaler blir det 200 PUT:ar.

Skapa POST /gvl/{gvl_id}/signals/reorder i plc_tool/backend/routers/gvl.py som tar {order: [signal_id_1, signal_id_2, ...]} och uppdaterar sort_order (eller motsvarande fält) i en enda transaktion. Returnera 204 No Content.

Uppdatera frontend att skicka en enda reorder-request istället för loop:en. Behåll optimistisk UI med rollback vid fel.

Lägg till test i plc_tool/tests/test_gvl_router.py. Kör pytest.
--- PROMPT END ---
```

---

## FAS 3 — Unifiera domänmodeller

### 3.1 — Extrahera delad domänkärna

**Detta är en större refaktor. Skapa en branch (`refactor/shared-domain`) och gör i en separat PR.**

```
--- PROMPT START ---
Kontext: IO-Gen har två parallella domänmodeller:
  - Root: models.py, hardware_library.py, addressing.py (dataklasser, används av legacy Streamlit + root-tester)
  - plc_tool/backend: db_models.py, hardware_library.py, routers/generate.py:derive_channel_address (SQLModel, används av FastAPI)

Samma koncept implementeras två gånger med inkompatibla serialiseringar. Adress-logiken dubbleras. HardwareDefinition-typen finns i två former.

Mål: Skapa en delad domän-kärna som båda lager importerar från.

Steg 1 (Skapa paket):
Skapa io_gen_core/ i repo-roten som ett installerbart paket (via pyproject.toml). Innehåll:
  - io_gen_core/models.py: Ren Python-dataklasser (INTE SQLModel) för Signal, HardwareCard, Project, ChannelAssignment, HardwareDefinition
  - io_gen_core/addressing.py: derive_channel_address, compute_card_offset, _card_address_width
  - io_gen_core/hardware.py: HardwareLibrary-klassen, laddning från JSON
  - io_gen_core/naming.py: IEC 61131-3-validering (extrahera från befintlig kod)
Ingen FastAPI/SQLModel/pandas i io_gen_core — ren domän-logik.

Steg 2 (plc_tool beroenden):
Uppdatera plc_tool/backend/db_models.py så att SQLModel-klasserna ärver eller är tunna wrappers kring io_gen_core:s dataklasser (use composition: en SQLModel.Signal har en .to_domain()-metod som returnerar io_gen_core.Signal).
Radera duplicate derive_channel_address i plc_tool/backend/routers/generate.py — anropa io_gen_core.addressing.derive_channel_address.
Radera duplicate HardwareDefinition i plc_tool/backend/hardware_library.py — importera från io_gen_core.

Steg 3 (Root / legacy beroenden):
Ändra root models.py, addressing.py, hardware_library.py så de också re-exporterar från io_gen_core (bakåtkompatibilitet) ELLER raderas om ingen längre använder dem. Sök `import models`, `from models import`, `from addressing import` i hela repot.

Steg 4 (Tester):
Flytta enhetstester för dataklasser, adress-matte, IEC-validering till io_gen_core/tests/. Behåll integrationstester i plc_tool/tests/ och root tests/.

Steg 5 (Extrahera delade helpers):
  - _cascade_delete_block finns i projects.py:72-98 och gvl.py:220-243. Extrahera till plc_tool/backend/utils/cascade.py.
  - _csv_cell / _csv_escape finns i generate.py:270-273 och reports.py:117-122. Extrahera till plc_tool/backend/utils/csv.py.
  - _signals_for_project finns i gvl.py:155-164 och reports.py:105-114. Extrahera till plc_tool/backend/utils/queries.py.
  - _get_block_or_404 finns i gvl.py, hardware.py, generate.py. Extrahera till plc_tool/backend/dependencies.py som FastAPI Depends.

Steg 6 (Type checking):
Lägg till pyproject.toml i repo-roten med mypy-config. Kör mypy io_gen_core/ och fixa typfel. plc_tool/ behöver inte mypy-rent från dag ett, men nytt io_gen_core ska vara det.

Steg 7 (Kör alla tester):
pytest (root) och cd plc_tool && pytest och cd io_gen_core && pytest. Alla ska vara gröna.

Detta är en stor refaktor — gör i en egen branch och commit:a i små steg (en per duplicate). Om något blir oklart, stanna och fråga hellre än att gissa.
--- PROMPT END ---
```

---

## FAS 4 — API-robusthet och hygien

### 4.1 — Input length limits

```
--- PROMPT START ---
Inga input-längder valideras på API-nivå. Signal-namn, beskrivningar, notes kan vara megabyte långa.

Gå igenom alla Pydantic-request-modeller i plc_tool/backend/routers/ och lägg till max_length:
  - name-fält: max_length=64 (IEC 61131-3 rekommenderar 64 eller lägre)
  - description: max_length=500
  - notes: max_length=2000
  - device_tag, unit: max_length=64
  - address: max_length=32

Använd Field(..., max_length=N) eller constr(max_length=N). Returnera 422 vid överträdelse (pydantic-default).

Lägg till test som POST:ar överlång sträng och verifierar 422.
--- PROMPT END ---
```

### 4.2 — Cascade delete via DB-nivå

```
--- PROMPT START ---
I plc_tool/backend/routers/projects.py:63-98 gör cascade delete en SELECT + DELETE per barn-rad. För 200 signaler + 20 kort blir det 400+ SQL-statements.

Uppdatera SQLModel-relationerna i db_models.py att inkludera sa_relationship_kwargs={"cascade": "all, delete-orphan"}. Sen kan du bara delete:a Project och allt rensas i en enda transaktion.

Om cascade på DB-nivå inte fungerar i SQLite pga foreign key constraints inte är på, aktivera dem med PRAGMA foreign_keys=ON i database.py connection init.

Uppdatera projects.py delete att bara göra session.delete(project) + commit. Ta bort manuell cascade.

Samma fix för _cascade_delete_block i gvl.py — använd DB-nivå-cascade.

Lägg till test som skapar ett projekt med många relationer och verifierar att DELETE project renar allt i en enda DB-round-trip (räkna SQL-anrop med sqlalchemy event).
--- PROMPT END ---
```

### 4.3 — CSV-import: komma-separator + delimiter-val

```
--- PROMPT START ---
Idag stödjer CSV-import bara semikolon-separator. Många CSV-exports (t.ex. engelskspråkig Excel på Mac) använder komma.

I plc_tool/backend/routers/gvl.py POST /gvl/{gvl_id}/signals/import-csv, auto-detektera delimiter med csv.Sniffer på de första 1024 bytes av filen. Fallback: semikolon. Tillåt också eksplicit delimiter-parameter i multipart-formen.

CSV-export: lägg till ?delimiter=; eller ?delimiter=, på GET /generate/{project_id}/csv-endpointen. Default semikolon för bakåtkompat.

Tester: Ladda en komma-separerad CSV och verifiera att den parsas korrekt.
--- PROMPT END ---
```

### 4.4 — Offline/air-gapped: bundla vendors

```
--- PROMPT START ---
Tailwind och Alpine.js laddas via CDN (cdn.tailwindcss.com, cdnjs). För industrimiljöer som ofta är air-gapped bryter detta första-körning.

Uppdatera build.py så att det:
  1. Laddar ner alpinejs@3.14.1 och en fryst Tailwind-build (PostCSS output med projektets faktiska klasser, inte runtime-kompilern) till plc_tool/backend/static/vendor/.
  2. Uppdaterar index.html att referera till /static/vendor/alpine.min.js och /static/vendor/tailwind.css.
  3. Har en CLI-flag --offline-only som verifierar att inga CDN-referenser finns kvar.

Komplikation: Tailwind runtime-CDN jitter-kompilerar klasser i browsern. För en fryst CSS behöver vi antingen en byggd Tailwind-CSS med alla använda klasser, eller byta till en statisk Tailwind-build-pipeline.

Lättaste vägen: Bundla Tailwind v3 standalone CLI (enkel binär) i build-steget som genererar static/vendor/tailwind.css utifrån static/**/*.{html,js}.

Verifiera: Starta servern utan nätverk, öppna localhost:8000, allt ska fungera.
--- PROMPT END ---
```

### 4.5 — Versionshistorik för projekt

```
--- PROMPT START ---
Projekt sparas "live" utan historik. Användaren kan inte se vad som ändrats eller återställa.

Implementera en enkel history-log:
  1. Ny tabell project_history: id, project_id, timestamp, user, action, entity_type, entity_id, before_json, after_json.
  2. SQLModel event-hook eller middleware som skriver log-rad vid INSERT/UPDATE/DELETE på Signal, HardwareCard, ChannelAssignment.
  3. GET /projects/{id}/history returnerar senaste N rader.
  4. UI: "Historik"-ikon i projektheader öppnar en timeline-panel.
  5. Valfritt: "Återställ"-knapp per history-post som diff:ar och återapplicerar (bara för begränsade fall, t.ex. deleted signal).

Skriv minst en integration-test som modifierar en signal och verifierar att historik-raden skapas.
--- PROMPT END ---
```

### 4.6 — Frontend-tester med Playwright

```
--- PROMPT START ---
Inga frontend-tester finns. Lägg till Playwright med en minimal testsuite:
  1. Installera playwright + pytest-playwright i plc_tool/requirements-dev.txt.
  2. Skapa plc_tool/tests/e2e/ med:
     - test_smoke.py: Öppna sidan, verifiera att GVL-listan laddas.
     - test_signal_edit.py: Skapa signal, redigera namn, spara, reload, verifiera att ändringen persisterade.
     - test_fill_down.py: Verifiera fill-down-flödet från Fas 1.4.
     - test_hardware_link.py: Verifiera auto-signal-creation från kanal (Fas 1.2).
  3. Lägg till en make e2e eller pytest-marker så att E2E kan köras separat (de är långsammare).
  4. Dokumentera i README hur man kör lokalt.
--- PROMPT END ---
```

---

## Anvisningar för agenten

När du kör en prompt ovan:

1. **Läs hela prompt-blocket först.** Varje block är självständigt — du behöver inte läsa hela ACTION_PLAN.md, men det kan hjälpa för kontext.
2. **Skapa en ny branch** för varje Fas (inte per prompt) så att du kan hålla ihop relaterade ändringar.
3. **Kör testsviten** efter varje prompt: `cd plc_tool && pytest`. Commit:a inte om tester är röda.
4. **Stanna och fråga** om något är oklart snarare än att gissa — särskilt för Fas 1.1 (adress-bugg), där formeln måste matcha användarens faktiska PLC.
5. **Commit-meddelanden**: använd `fix:`, `feat:`, `refactor:`, `chore:`-prefix. Referera till relevant Fas (t.ex. `feat(plc_tool): add fill-down with auto-increment (Fas 1.4)`).
6. **Om en prompt stöter på konflikt med en tidigare pending change**, gör den tidigare först. Beroenden är ordnade uppifrån och ner.

## Rekommenderad körordning

1. Fas 0 (allt) — 1 dag
2. Fas 1.1 (adressbugg) — 1-2 dagar, kräver ev. input från dig om faktisk PLC-adressering
3. Fas 1.2-1.4 — 2-3 dagar
4. Fas 2 — 3-5 dagar (välj de viktigaste först: 2.1, 2.2, 2.3)
5. Fas 3 (refaktor) — 3-5 dagar, egen PR
6. Fas 4 — pågående, välj per behov
