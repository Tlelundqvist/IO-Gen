from __future__ import annotations

import json
import uuid
from dataclasses import replace
from io import BytesIO

import pandas as pd
import streamlit as st

from addressing import derive_channel_address
from generator import render_project
from hardware_library import (
    HardwareDefinition,
    accept_library_snapshot,
    card_from_definition,
    changed_library_cards,
    definition_from_dict,
    definitions_by_key,
    export_hardware_library_csv,
    import_hardware_library_csv,
    load_hardware_library,
    next_variant_name,
    save_hardware_library,
    sync_cards_from_library,
)
from mapping import dataframe_to_signals, enhance_mapping_from_values, rows_to_signals, suggest_mapping
from models import ChannelAssignment, ColumnMapping, Direction, GenerationProfile, HardwareCard, Project, Severity, Signal, SignalCategory, SignalType
from parser import read_tabular_file, read_with_header_row
from rules import profile_legacy, profile_minimal, profile_wago_standard
from storage import load_mapping_profiles, load_project, project_from_dict, save_mapping_profile, save_project
from validation import index_hardware_issues, validate_hardware, validate_project, validation_summary


st.set_page_config(page_title="WAGO GVL Generator", layout="wide")


@st.cache_data
def _cached_hw_issues(project_dict: dict) -> tuple[list, dict]:
    p = project_from_dict(project_dict)
    issues = validate_hardware(p)
    return issues, index_hardware_issues(issues)


MODEL_FIELDS = [
    "name",
    "description",
    "plc_data_type",
    "signal_type",
    "signal_category",
    "direction",
    "group",
    "address",
    "normal_state",
    "engineering_unit",
    "system",
    "component",
    "signal",
    "target_gvl",
    "notes",
]


def project() -> Project:
    if "project" not in st.session_state:
        st.session_state.project = Project()
    return st.session_state.project


def set_project(value: Project) -> None:
    st.session_state.project = value


def signal_rows(signals: list[Signal]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "selected": False,
                "include_in_output": signal.include_in_output,
                "name": signal.name,
                "description": signal.description,
                "plc_data_type": signal.plc_data_type,
                "signal_type": signal.signal_type.value,
                "signal_category": signal.signal_category.value,
                "direction": signal.direction.value,
                "group": signal.group,
                "address": signal.address,
                "normal_state": signal.normal_state,
                "raw_enabled": signal.raw_enabled,
                "scaling_enabled": signal.scaling_enabled,
                "fault_alarm_enabled": signal.fault_alarm_enabled,
                "engineering_unit": signal.engineering_unit,
                "system": signal.system,
                "component": signal.component,
                "signal": signal.signal,
                "target_gvl": signal.target_gvl,
                "notes": signal.notes,
                "source_row_index": signal.source_row_index,
            }
            for signal in signals
        ]
    )



def mapping_editor(df: pd.DataFrame, mapping: ColumnMapping) -> ColumnMapping:
    rows = []
    for column in df.columns:
        rows.append({"Source column": column, "Field": mapping.source_to_field.get(column, "")})
    edited = st.data_editor(
        pd.DataFrame(rows),
        use_container_width=True,
        hide_index=True,
        column_config={"Field": st.column_config.SelectboxColumn("Field", options=[""] + MODEL_FIELDS)},
        key="mapping_editor",
    )
    return ColumnMapping(
        source_to_field={row["Source column"]: row["Field"] for _, row in edited.iterrows() if row["Field"]},
        profile_name=mapping.profile_name,
        header_row_index=mapping.header_row_index,
    )


def hardware_definition_rows(definitions: list[HardwareDefinition]) -> pd.DataFrame:
    return pd.DataFrame([definition.to_dict() for definition in definitions])


def rows_to_hardware_definitions(rows: pd.DataFrame) -> list[HardwareDefinition]:
    definitions: list[HardwareDefinition] = []
    for _, row in rows.fillna("").iterrows():
        if not str(row.get("card_type", "")).strip():
            continue
        definitions.append(definition_from_dict(row.to_dict()))
    return definitions


def hardware_display_name(definition: HardwareDefinition) -> str:
    return f"{definition.manufacturer} {definition.card_type} ({definition.variant})"


def profile_controls(profile: GenerationProfile) -> GenerationProfile:
    profile_names = ["WAGO Standard", "Legacy Compatible", "Minimal"]
    current_name = profile.name if profile.name in profile_names else "Legacy Compatible" if profile.legacy_compatible else "WAGO Standard"
    selected = st.selectbox("Generation profile", profile_names, index=profile_names.index(current_name))
    factories = {"WAGO Standard": profile_wago_standard, "Legacy Compatible": profile_legacy, "Minimal": profile_minimal}
    updated = factories[selected]()
    base = profile if profile.name == selected else updated
    updated.default_gvl_name = st.text_input("Default GVL name", value=base.default_gvl_name or updated.default_gvl_name)
    updated.grouping_strategy = st.selectbox(
        "Grouping strategy",
        ["one_gvl", "by_signal_type", "by_group", "by_target_gvl"],
        index=["one_gvl", "by_signal_type", "by_group", "by_target_gvl"].index(base.grouping_strategy) if base.grouping_strategy in ["one_gvl", "by_signal_type", "by_group", "by_target_gvl"] else 0,
    )
    updated.include_addresses = st.checkbox("Emit AT addresses", value=base.include_addresses)
    updated.include_raw_for_ai = st.checkbox("Emit RAW variables for analog inputs", value=base.include_raw_for_ai)
    updated.require_raw_for_ai = st.checkbox("Require RAW for analog inputs", value=base.require_raw_for_ai)
    updated.include_symbol_none_on_raw = st.checkbox("Hide RAW variables from symbol export", value=base.include_symbol_none_on_raw)
    updated.alarms.emit_fault_alarm_for_ai = st.checkbox("Emit AI sensor fault alarm variables", value=base.alarms.emit_fault_alarm_for_ai)
    updated.scaling.emit_helpers = st.checkbox("Emit scaling helper variables", value=base.scaling.emit_helpers)
    updated.emit_nc_no_comments = st.checkbox("Emit NC/NO comments", value=base.emit_nc_no_comments)
    updated.naming.raw_pattern = st.text_input("RAW naming pattern", value=base.naming.raw_pattern)
    updated.naming.alarm_pattern = st.text_input("Alarm naming pattern", value=base.naming.alarm_pattern)
    updated.comments.pattern = st.text_input("Comment pattern", value=base.comments.pattern)
    return updated


def import_tab() -> None:
    current = project()
    st.subheader("Import IO list")
    upload = st.file_uploader("Excel or CSV file", type=["xlsx", "xls", "xlsm", "csv"])
    load_json = st.file_uploader("Or load saved project JSON", type=["json"])
    if load_json:
        set_project(load_project(load_json))
        st.success("Project loaded.")
        st.rerun()
    if not upload:
        st.info("Upload an IO list to begin. CSV and Excel workbooks are supported.")
        if st.button("Start with empty project"):
            project()
            st.success("Empty project initialized. Use the Hardware and Signals tabs to build manually.")
        return

    data = upload.getvalue()
    workbook = read_tabular_file(BytesIO(data), upload.name)
    sheet_name = st.selectbox("Sheet", list(workbook.sheets.keys()))
    header_row = st.number_input("Header row number", min_value=1, value=1, help="Use this when exports contain title rows above the real headers.")
    df = read_with_header_row(BytesIO(data), sheet_name, int(header_row) - 1, upload.name)
    st.session_state.raw_df = df
    st.write("Preview")
    st.dataframe(df.head(30), use_container_width=True)
    if st.button("Use this sheet"):
        current.raw_preview_columns = list(df.columns)
        current.mapping = enhance_mapping_from_values(df, suggest_mapping(df.columns))
        set_project(current)
        st.success("Sheet loaded and mapping suggestions created.")


def mapping_tab() -> None:
    current = project()
    df = st.session_state.get("raw_df")
    if df is None:
        st.info(
            "Upload an Excel or CSV file in the Import tab first, then click "
            "'Use this sheet'. Saved project JSON can restore signals, but it "
            "does not restore the raw table needed for column mapping."
        )
        return
    st.subheader("Column mapping")
    profiles = load_mapping_profiles()
    if profiles:
        selected = st.selectbox("Load mapping preset", [""] + [profile.profile_name for profile in profiles])
        if selected:
            current.mapping = next(profile for profile in profiles if profile.profile_name == selected)
    current.mapping = mapping_editor(df, current.mapping)
    current.mapping.profile_name = st.text_input("Mapping preset name", value=current.mapping.profile_name)
    col1, col2 = st.columns(2)
    if col1.button("Parse signals"):
        current.signals = dataframe_to_signals(df, current.mapping)
        set_project(current)
        st.success(f"Parsed {len(current.signals)} signals.")
    if col2.button("Save mapping preset"):
        path = save_mapping_profile(current.mapping)
        st.success(f"Saved preset: {path}")


def signals_tab() -> None:
    current = project()
    st.subheader("Signals")
    if not current.signals:
        st.info("Parse mapped rows first, or add a signal manually.")
    bulk_col1, bulk_col2 = st.columns([1, 5])
    with bulk_col1:
        bulk_count = st.number_input("Blank rows", min_value=1, max_value=100, value=5, step=1, label_visibility="collapsed")
    with bulk_col2:
        if st.button(f"Add {int(bulk_count)} blank row(s)"):
            current.signals.extend(Signal() for _ in range(int(bulk_count)))
            set_project(current)
            st.rerun()
    search = st.text_input("Search", "")
    type_filter = st.multiselect("Signal type", [item.value for item in SignalType])
    group_values = sorted({signal.group for signal in current.signals if signal.group})
    group_filter = st.multiselect("Group", group_values)
    system_values = sorted({signal.system for signal in current.signals if signal.system})
    system_filter = st.multiselect("System", system_values)
    show_invalid_only = st.checkbox("Show only invalid rows")
    invalid_indexes = {issue.row_index for issue in validate_project(current) if issue.severity == Severity.ERROR and issue.row_index is not None}
    rows = signal_rows(current.signals)
    filtered = rows
    if search and not rows.empty:
        filtered = filtered[filtered.astype(str).apply(lambda row: row.str.contains(search, case=False, regex=False).any(), axis=1)]
    if type_filter and not filtered.empty:
        filtered = filtered[filtered["signal_type"].isin(type_filter)]
    if group_filter and not filtered.empty:
        filtered = filtered[filtered["group"].isin(group_filter)]
    if system_filter and not filtered.empty:
        filtered = filtered[filtered["system"].isin(system_filter)]
    if show_invalid_only and not filtered.empty:
        filtered = filtered[filtered["source_row_index"].isin(invalid_indexes)]
    st.caption(f"Showing {len(filtered)} of {len(rows)} signals")
    edited = st.data_editor(
        filtered,
        use_container_width=True,
        num_rows="dynamic",
        column_config={
            "signal_category": st.column_config.SelectboxColumn("Category", options=[item.value for item in SignalCategory]),
            "signal_type": st.column_config.SelectboxColumn("Signal type", options=[item.value for item in SignalType]),
            "direction": st.column_config.SelectboxColumn("Direction", options=[item.value for item in Direction]),
            "normal_state": st.column_config.SelectboxColumn("NC/NO", options=["", "NC", "NO"]),
            "include_in_output": st.column_config.CheckboxColumn("Include"),
            "selected": st.column_config.CheckboxColumn("Select"),
            "raw_enabled": st.column_config.CheckboxColumn("RAW"),
            "scaling_enabled": st.column_config.CheckboxColumn("Scaling"),
            "fault_alarm_enabled": st.column_config.CheckboxColumn("Alarm"),
            "source_row_index": st.column_config.NumberColumn("Source row", disabled=True),
        },
        key="signals_editor",
    )
    selected_indexes = set(edited[edited["selected"]].index.tolist()) if "selected" in edited.columns and not edited.empty else set()
    if st.button("Duplicate selected") and selected_indexes:
        for idx in sorted(selected_indexes):
            if idx < len(current.signals):
                current.signals.append(replace(current.signals[idx], id=str(uuid.uuid4())))
        set_project(current)
        st.rerun()
    if st.button("Apply table edits"):
        if search or type_filter or group_filter or show_invalid_only:
            merged = rows.copy()
            for idx, row in edited.iterrows():
                merged.loc[idx] = row
            current.signals = rows_to_signals(merged, current.signals)
        else:
            current.signals = rows_to_signals(edited, current.signals)
        set_project(current)
        st.success("Signal edits applied.")
    with st.expander("Bulk edit filtered rows"):
        st.caption("Select rows in the table above, then apply a bulk edit. If nothing is selected, the edit applies to all currently filtered rows.")
        include = st.selectbox("Include in output", ["No change", "Include", "Exclude"])
        signal_type = st.selectbox("Set signal type", ["No change"] + [item.value for item in SignalType])
        group = st.text_input("Set group")
        if st.button("Apply bulk edit"):
            indexes = selected_indexes or set(filtered.index.tolist())
            for idx, signal in enumerate(current.signals):
                if idx in indexes:
                    if include == "Include":
                        signal.include_in_output = True
                    if include == "Exclude":
                        signal.include_in_output = False
                    if signal_type != "No change":
                        signal.signal_type = SignalType(signal_type)
                    if group:
                        signal.group = group
            set_project(current)
            st.success("Bulk edit applied.")
    with st.expander("Add signal manually"):
        with st.form("add_signal_form", clear_on_submit=True):
            col_a, col_b, col_c = st.columns(3)
            with col_a:
                new_name = st.text_input("Name *", value="")
                new_type = st.selectbox("Signal type", [t.value for t in SignalType])
                new_category = st.selectbox("Signal category", [c.value for c in SignalCategory])
            with col_b:
                new_dtype = st.text_input("PLC data type", value="BOOL")
                new_address = st.text_input("Address (AT)", value="")
                new_target_gvl = st.text_input("Target GVL", value="")
            with col_c:
                new_desc = st.text_input("Description", value="")
                new_group = st.text_input("Group", value="")
            submitted = st.form_submit_button("Add signal")
        if submitted:
            if not new_name.strip():
                st.error("Name is required.")
            else:
                current.signals.append(Signal(
                    name=new_name.strip(),
                    signal_type=SignalType(new_type),
                    signal_category=SignalCategory(new_category),
                    plc_data_type=new_dtype.strip(),
                    address=new_address.strip(),
                    description=new_desc.strip(),
                    group=new_group.strip(),
                    target_gvl=new_target_gvl.strip(),
                ))
                set_project(current)
                st.success(f"Added signal '{new_name.strip()}'.")
                st.rerun()


def validation_tab() -> None:
    current = project()
    st.subheader("Validation")
    issues = validate_project(current)
    summary = validation_summary(issues)
    st.metric("Errors", summary["errors"])
    st.metric("Warnings", summary["warnings"])
    st.metric("Suggestions", summary["suggestions"])
    if not issues:
        st.success("No validation issues.")
        return
    df = pd.DataFrame([{**issue.__dict__, "severity": issue.severity.value} for issue in issues])
    severity = st.multiselect("Severity", ["error", "warning", "info"], default=["error", "warning", "info"])
    st.dataframe(df[df["severity"].isin(severity)], use_container_width=True, hide_index=True)
    row = st.number_input("Jump to source row", min_value=0, value=0, help="Use this row number in the Signals tab filter/search to find the affected signal.")
    if st.button("Show row details"):
        matches = [signal for signal in current.signals if signal.source_row_index == row]
        st.json(matches[0].source_metadata if matches else {"message": "No matching source row."})


def hardware_library_tab() -> None:
    st.subheader("Hardware library")
    st.caption("Manage reusable IO card definitions across manufacturers. The Hardware tab uses this library.")

    definitions = load_hardware_library()

    with st.expander("Import CSV"):
        st.write("CSV columns: manufacturer, card_type, variant, description, channel_count, signal_type")
        uploaded = st.file_uploader("Hardware CSV", type=["csv"], key="hardware_library_import")
        duplicate_policy = st.selectbox(
            "If a card already exists",
            ["overwrite", "variant", "skip"],
            format_func={
                "overwrite": "Save over existing",
                "variant": "Import as variant",
                "skip": "Skip duplicate",
            }.get,
            key="hardware_library_duplicate_policy",
        )
        if uploaded and st.button("Import hardware CSV", key="hardware_library_import_button"):
            try:
                imported = import_hardware_library_csv(
                    uploaded.getvalue().decode("utf-8-sig"),
                    definitions,
                    duplicate_policy=duplicate_policy,
                )
            except Exception as exc:
                st.error(f"Could not import hardware CSV: {exc}")
            else:
                save_hardware_library(imported)
                st.success(f"Imported hardware library with {len(imported)} card definition(s).")
                st.rerun()

    edited = st.data_editor(
        hardware_definition_rows(definitions),
        use_container_width=True,
        hide_index=True,
        num_rows="dynamic",
        column_config={
            "manufacturer": st.column_config.TextColumn("Manufacturer", required=True),
            "card_type": st.column_config.TextColumn("Card type", required=True),
            "variant": st.column_config.TextColumn("Variant"),
            "description": st.column_config.TextColumn("Description"),
            "channel_count": st.column_config.NumberColumn("Channels", min_value=0, step=1, required=True),
            "signal_type": st.column_config.SelectboxColumn("Signal type", options=[item.value for item in SignalType], required=True),
        },
        key="hardware_library_editor",
    )

    col_save, col_export = st.columns(2)
    with col_save:
        if st.button("Save hardware library", type="primary", key="hardware_library_save"):
            try:
                updated = rows_to_hardware_definitions(edited)
            except Exception as exc:
                st.error(f"Could not save hardware library: {exc}")
            else:
                save_hardware_library(updated)
                st.success(f"Saved {len(updated)} hardware card definition(s).")
                st.rerun()
    with col_export:
        st.download_button(
            "Export hardware CSV",
            data=export_hardware_library_csv(definitions),
            file_name="hardware_library.csv",
            mime="text/csv",
            key="hardware_library_export",
        )


def hardware_tab() -> None:
    current = project()
    definitions = load_hardware_library()
    current.hardware_cards = sync_cards_from_library(current.hardware_cards, definitions)
    set_project(current)
    definition_lookup = definitions_by_key(definitions)

    st.subheader("Hardware configuration")
    st.caption("Define IO cards, assign signals to channels. Addresses are derived automatically on generation.")

    changes = changed_library_cards(current.hardware_cards, definitions)
    if changes:
        st.warning(
            f"{len(changes)} project card(s) use library definitions that changed. "
            "The project is using the latest library values now."
        )
        for change in changes:
            st.caption(
                f"{change.card.manufacturer} {change.card.card_type} ({change.card.variant}) "
                f"changed from {change.previous.channel_count} {change.previous.signal_type.value} "
                f"to {change.current.channel_count} {change.current.signal_type.value}."
            )
            col_accept, col_variant = st.columns(2)
            with col_accept:
                if st.button("Save over project card", key=f"hw_accept_{change.card.id}"):
                    accept_library_snapshot(change.card, change.current)
                    set_project(current)
                    st.rerun()
            with col_variant:
                if st.button("Save previous as variant", key=f"hw_variant_{change.card.id}"):
                    previous = change.previous
                    previous.variant = next_variant_name(
                        definitions,
                        previous.manufacturer,
                        previous.card_type,
                        previous.variant,
                    )
                    save_hardware_library(definitions + [previous])
                    change.card.card_type = previous.card_type
                    change.card.description = previous.description
                    change.card.channel_count = previous.channel_count
                    change.card.signal_type = previous.signal_type
                    change.card.manufacturer = previous.manufacturer
                    change.card.variant = previous.variant
                    change.card.library_key = previous.key
                    change.card.library_signature = previous.signature
                    change.card.library_snapshot = previous.to_dict()
                    set_project(current)
                    st.rerun()

    with st.expander("Add hardware card", expanded=not bool(current.hardware_cards)):
        if not definitions:
            st.warning("The hardware library is empty. Add card definitions in the Hardware Library tab first.")
            return
        col1, col2, col3, col4 = st.columns(4)
        manufacturers = sorted({definition.manufacturer for definition in definitions if definition.manufacturer})
        with col1:
            selected_manufacturer = st.selectbox("Manufacturer", manufacturers, key="hw_lib_manufacturer")
        card_types = sorted({
            definition.card_type
            for definition in definitions
            if definition.manufacturer == selected_manufacturer
        })
        with col2:
            selected_card_type = st.selectbox("Card type", card_types, key="hw_lib_card_type")
        variants = sorted({
            definition.variant
            for definition in definitions
            if definition.manufacturer == selected_manufacturer and definition.card_type == selected_card_type
        })
        with col3:
            selected_variant = st.selectbox("Variant", variants, key="hw_lib_variant")
        with col4:
            new_rack = st.number_input("Rack", min_value=0, value=0, step=1, key="hw_new_rack")
        new_slot = st.number_input("Slot", min_value=0, value=0, step=1, key="hw_new_slot")
        selected_key = next(
            definition.key
            for definition in definitions
            if (
                definition.manufacturer == selected_manufacturer
                and definition.card_type == selected_card_type
                and definition.variant == selected_variant
            )
        )
        selected_definition = definition_lookup[selected_key]
        st.caption(
            f"{selected_definition.description or selected_definition.card_type} - "
            f"{selected_definition.channel_count} channels - {selected_definition.signal_type.value}"
        )

        occupied = {(c.rack, c.slot) for c in current.hardware_cards}
        slot_conflict = (int(new_rack), int(new_slot)) in occupied
        if slot_conflict:
            st.warning(f"Rack {int(new_rack)} / Slot {int(new_slot)} is already occupied.")
        if st.button("Add card", key="hw_add", disabled=slot_conflict):
            current.hardware_cards = current.hardware_cards + [
                card_from_definition(selected_definition, int(new_slot), int(new_rack))
            ]
            set_project(current)
            st.rerun()

    if not current.hardware_cards:
        st.info("No hardware cards configured. Add a card above.")
        return

    sorted_cards = sorted(current.hardware_cards, key=lambda c: (c.rack, c.slot))
    st.dataframe(
        pd.DataFrame([
            {
                "Rack": c.rack,
                "Slot": c.slot,
                "Manufacturer": c.manufacturer,
                "Type": c.card_type,
                "Variant": c.variant,
                "Channels": c.channel_count,
                "Signal type": c.signal_type.value,
                "Description": c.description,
                "Library status": "Changed" if any(change.card.id == c.id for change in changes) else "Current",
            }
            for c in sorted_cards
        ]),
        use_container_width=True,
        hide_index=True,
    )

    hw_issues, issues_by_channel = _cached_hw_issues(current.to_dict())
    if hw_issues:
        from models import Severity as _Sev
        n_err = sum(1 for i in hw_issues if i.severity == _Sev.ERROR)
        n_warn = sum(1 for i in hw_issues if i.severity == _Sev.WARNING)
        parts = []
        if n_err:
            parts.append(f"{n_err} error(s)")
        if n_warn:
            parts.append(f"{n_warn} warning(s)")
        st.error(f"Hardware configuration: {', '.join(parts)}. Save will still work - resolve before generating.")
        for issue in hw_issues:
            ch_label = f" ch {issue.channel_index}" if issue.channel_index is not None else ""
            card_label = next(
                (f"{c.card_type} (rack {c.rack}, slot {c.slot})"
                 for c in current.hardware_cards if c.id == issue.card_id),
                issue.card_id or "unknown card",
            )
            st.caption(f"{card_label}{ch_label}: {issue.message}")

    id_to_display: dict[str, str] = {}
    display_to_id: dict[str, str] = {}
    name_seen: dict[str, int] = {}
    for sig in current.signals:
        base = sig.name.strip() if sig.name.strip() else f"(unnamed {sig.id[:6]})"
        count = name_seen.get(base, 0)
        name_seen[base] = count + 1
        display = base if count == 0 else f"{base} [{count}]"
        id_to_display[sig.id] = display
        display_to_id[display] = sig.id
    signal_options = ["- unassigned -"] + list(id_to_display.values())

    assignment_lookup: dict[tuple[str, int], str] = {
        (a.card_id, a.channel_index): a.signal_id
        for a in current.channel_assignments
    }

    st.divider()
    new_assignments: list[ChannelAssignment] = []
    for card in sorted_cards:
        assigned_count = sum(1 for a in current.channel_assignments if a.card_id == card.id)
        label = (
            f"Rack {card.rack} - Slot {card.slot} - {card.manufacturer} {card.card_type} "
            f"({card.variant}) - {assigned_count}/{card.channel_count} assigned"
        )
        with st.expander(label):
            if st.button("Remove card", key=f"hw_remove_{card.id}"):
                current.hardware_cards = [c for c in current.hardware_cards if c.id != card.id]
                current.channel_assignments = [
                    a for a in current.channel_assignments if a.card_id != card.id
                ]
                set_project(current)
                st.rerun()
            if card.channel_count == 0:
                st.warning("Channel count is 0 - no channels to assign.")
                continue
            st.caption(
                f"{card.channel_count} channels - {card.signal_type.value} - "
                "addresses derived from rack/slot configuration"
            )
            for ch_idx in range(card.channel_count):
                current_sig_id = assignment_lookup.get((card.id, ch_idx), "")
                current_display = id_to_display.get(current_sig_id, "")
                default_idx = signal_options.index(current_display) if current_display in signal_options else 0
                col_ch, col_sig, col_addr = st.columns([1, 4, 2])
                with col_ch:
                    st.markdown(f"**Ch {ch_idx}**")
                with col_sig:
                    selected_display = st.selectbox(
                        "Signal",
                        options=signal_options,
                        index=default_idx,
                        key=f"hw_ch_{card.id}_{ch_idx}",
                        label_visibility="collapsed",
                    )
                with col_addr:
                    st.code(derive_channel_address(card, ch_idx, sorted_cards), language=None)
                for issue in issues_by_channel.get((card.id, ch_idx), []):
                    st.warning(issue.message)
                sig_id = display_to_id.get(selected_display, "")
                if sig_id:
                    new_assignments.append(
                        ChannelAssignment(card_id=card.id, channel_index=ch_idx, signal_id=sig_id)
                    )

    st.divider()
    col_save, col_status = st.columns([1, 3])
    with col_save:
        if st.button("Save channel assignments", type="primary", key="hw_save"):
            current.channel_assignments = new_assignments
            set_project(current)
            st.success(f"Saved {len(new_assignments)} assignment(s).")
    with col_status:
        if current.channel_assignments:
            st.caption(
                f"{len(current.channel_assignments)} channel(s) currently assigned across "
                f"{len(current.hardware_cards)} card(s)."
            )
        else:
            st.caption("No channels assigned yet. Use the dropdowns above and click Save.")
    return

    st.subheader("Hardware configuration")
    st.caption("Define IO cards, assign signals to channels. Addresses are derived automatically on generation.")

    # ------------------------------------------------------------------
    # Add card
    # ------------------------------------------------------------------
    known_types = list(WAGO_CARD_SPECS.keys())
    with st.expander("Add hardware card", expanded=not bool(current.hardware_cards)):
        col1, col2, col3 = st.columns(3)
        with col1:
            new_type = st.selectbox("Card type", known_types + ["— custom —"], key="hw_new_type")
        with col2:
            new_slot = st.number_input("Slot", min_value=0, value=0, step=1, key="hw_new_slot")
        with col3:
            new_rack = st.number_input("Rack", min_value=0, value=0, step=1, key="hw_new_rack")
        new_desc = st.text_input("Description (optional)", key="hw_new_desc")

        is_custom = new_type == "— custom —"
        if is_custom:
            col_ctype, col_cch, col_csig = st.columns(3)
            with col_ctype:
                custom_type_name = st.text_input("Type name", key="hw_custom_type")
            with col_cch:
                custom_ch_count = st.number_input("Channel count", min_value=1, value=8, step=1, key="hw_custom_ch")
            with col_csig:
                custom_sig_type = st.selectbox("Signal type", [t.value for t in SignalType], key="hw_custom_sig")
            ch_count, sig_type_val = int(custom_ch_count), custom_sig_type
            st.caption(f"{ch_count} channels · {sig_type_val}")
        else:
            ch_count, sig_type_enum = WAGO_CARD_SPECS[new_type]
            sig_type_val = sig_type_enum.value
            custom_type_name = ""
            st.caption(f"{ch_count} channels · {sig_type_val}")

        occupied = {(c.rack, c.slot) for c in current.hardware_cards}
        slot_conflict = (int(new_rack), int(new_slot)) in occupied
        if slot_conflict:
            st.warning(f"Rack {int(new_rack)} / Slot {int(new_slot)} is already occupied.")

        if st.button("Add card", key="hw_add", disabled=slot_conflict):
            if is_custom:
                new_card = HardwareCard(
                    card_type=custom_type_name.strip() or "custom",
                    slot=int(new_slot),
                    rack=int(new_rack),
                    description=new_desc.strip(),
                    channel_count=ch_count,
                    signal_type=SignalType(sig_type_val),
                )
            else:
                new_card = card_from_type(new_type, int(new_slot), int(new_rack), new_desc)
            current.hardware_cards = current.hardware_cards + [new_card]
            set_project(current)
            st.rerun()

    if not current.hardware_cards:
        st.info("No hardware cards configured. Add a card above.")
        return

    # ------------------------------------------------------------------
    # Overview table
    # ------------------------------------------------------------------
    sorted_cards = sorted(current.hardware_cards, key=lambda c: (c.rack, c.slot))
    st.dataframe(
        pd.DataFrame([
            {
                "Rack": c.rack,
                "Slot": c.slot,
                "Type": c.card_type,
                "Channels": c.channel_count,
                "Signal type": c.signal_type.value,
                "Description": c.description,
            }
            for c in sorted_cards
        ]),
        use_container_width=True,
        hide_index=True,
    )

    # ------------------------------------------------------------------
    # Hardware validation summary
    # ------------------------------------------------------------------
    hw_issues, issues_by_channel = _cached_hw_issues(current.to_dict())
    if hw_issues:
        from models import Severity as _Sev
        n_err = sum(1 for i in hw_issues if i.severity == _Sev.ERROR)
        n_warn = sum(1 for i in hw_issues if i.severity == _Sev.WARNING)
        parts = []
        if n_err:
            parts.append(f"{n_err} error(s)")
        if n_warn:
            parts.append(f"{n_warn} warning(s)")
        st.error(f"Hardware configuration: {', '.join(parts)}. Save will still work — resolve before generating.")
        for issue in hw_issues:
            icon = "🔴" if issue.severity == _Sev.ERROR else "🟡"
            ch_label = f" ch {issue.channel_index}" if issue.channel_index is not None else ""
            card_label = next(
                (f"{c.card_type} (rack {c.rack}, slot {c.slot})"
                 for c in current.hardware_cards if c.id == issue.card_id),
                issue.card_id or "unknown card",
            )
            st.caption(f"{icon} **{card_label}{ch_label}** — {issue.message}")

    # ------------------------------------------------------------------
    # Signal display-name lookup (collision-safe)
    # ------------------------------------------------------------------
    id_to_display: dict[str, str] = {}
    display_to_id: dict[str, str] = {}
    name_seen: dict[str, int] = {}
    for sig in current.signals:
        base = sig.name.strip() if sig.name.strip() else f"(unnamed {sig.id[:6]})"
        count = name_seen.get(base, 0)
        name_seen[base] = count + 1
        display = base if count == 0 else f"{base} [{count}]"
        id_to_display[sig.id] = display
        display_to_id[display] = sig.id
    signal_options = ["— unassigned —"] + list(id_to_display.values())

    # Existing assignment lookup: (card_id, channel_index) → signal_id
    assignment_lookup: dict[tuple[str, int], str] = {
        (a.card_id, a.channel_index): a.signal_id
        for a in current.channel_assignments
    }

    # ------------------------------------------------------------------
    # Per-card expanders — render dropdowns, collect pending assignments
    # ------------------------------------------------------------------
    st.divider()
    new_assignments: list[ChannelAssignment] = []

    for card in sorted_cards:
        assigned_count = sum(
            1 for a in current.channel_assignments if a.card_id == card.id
        )
        label = (
            f"Rack {card.rack} · Slot {card.slot} · {card.card_type}"
            + (f" — {card.description}" if card.description else "")
            + f"  ({assigned_count}/{card.channel_count} assigned)"
        )

        with st.expander(label):
            if st.button("Remove card", key=f"hw_remove_{card.id}"):
                current.hardware_cards = [c for c in current.hardware_cards if c.id != card.id]
                current.channel_assignments = [
                    a for a in current.channel_assignments if a.card_id != card.id
                ]
                set_project(current)
                st.rerun()

            if card.channel_count == 0:
                st.warning("Channel count is 0 — no channels to assign.")
                continue

            st.caption(f"{card.channel_count} channels · {card.signal_type.value} · "
                       f"addresses derived from rack/slot configuration")

            for ch_idx in range(card.channel_count):
                current_sig_id = assignment_lookup.get((card.id, ch_idx), "")
                current_display = id_to_display.get(current_sig_id, "")
                default_idx = (
                    signal_options.index(current_display)
                    if current_display in signal_options
                    else 0
                )
                col_ch, col_sig, col_addr = st.columns([1, 4, 2])
                with col_ch:
                    st.markdown(f"**Ch {ch_idx}**")
                with col_sig:
                    selected_display = st.selectbox(
                        f"Signal",
                        options=signal_options,
                        index=default_idx,
                        key=f"hw_ch_{card.id}_{ch_idx}",
                        label_visibility="collapsed",
                    )
                with col_addr:
                    addr = derive_channel_address(card, ch_idx, sorted_cards)
                    st.code(addr, language=None)
                ch_issues = issues_by_channel.get((card.id, ch_idx), [])
                for _ci in ch_issues:
                    st.warning(_ci.message, icon="⚠️")
                sig_id = display_to_id.get(selected_display, "")
                if sig_id:
                    new_assignments.append(
                        ChannelAssignment(
                            card_id=card.id,
                            channel_index=ch_idx,
                            signal_id=sig_id,
                        )
                    )

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------
    st.divider()
    col_save, col_status = st.columns([1, 3])
    with col_save:
        if st.button("Save channel assignments", type="primary", key="hw_save"):
            current.channel_assignments = new_assignments
            set_project(current)
            st.success(f"Saved {len(new_assignments)} assignment(s).")
    with col_status:
        if current.channel_assignments:
            st.caption(
                f"{len(current.channel_assignments)} channel(s) currently assigned across "
                f"{len(current.hardware_cards)} card(s)."
            )
        else:
            st.caption("No channels assigned yet. Use the dropdowns above and click Save.")


def generate_tab() -> None:
    current = project()
    st.subheader("Generate GVL")
    current.generation_profile = profile_controls(current.generation_profile)

    if current.hardware_cards and current.channel_assignments:
        st.info(
            f"Hardware addressing active: {len(current.channel_assignments)} channel(s) "
            f"resolved from hardware configuration. Manual addresses on assigned signals "
            f"are overridden for this output."
        )

    hw_issues, _ = _cached_hw_issues(current.to_dict())
    proj_issues = validate_project(current)
    errors = [i for i in list(hw_issues) + list(proj_issues) if i.severity == Severity.ERROR]
    if errors:
        st.error(f"{len(errors)} validation error(s) must be resolved before generating.")
        for e in errors:
            st.caption(f"• {e.message}")
        return

    outputs = render_project(current)
    if not outputs:
        st.info("No included signals to generate.")
        return
    for block_name, code in outputs.items():
        st.markdown(f"**{block_name}**")
        st.code(code, language="pascal")
        st.download_button(f"Export {block_name}.gvl", code, file_name=f"{block_name}.gvl", mime="text/plain")
    with st.expander("Compatibility review"):
        legacy_project = Project(name=current.name, signals=current.signals, mapping=current.mapping, generation_profile=profile_legacy())
        clean_project = Project(name=current.name, signals=current.signals, mapping=current.mapping, generation_profile=profile_wago_standard())
        st.write("Legacy-compatible output blocks:", ", ".join(render_project(legacy_project).keys()) or "none")
        st.write("Clean output blocks:", ", ".join(render_project(clean_project).keys()) or "none")
        st.caption("Review naming, RAW variables, NC/NO comments, hidden symbol attributes, and alarm helpers before importing into CODESYS.")


def settings_tab() -> None:
    current = project()
    st.subheader("Project settings")
    current.name = st.text_input("Project name", value=current.name)
    current.notes = st.text_area("Notes", value=current.notes)
    set_project(current)

    col_save, col_load = st.columns(2)
    with col_save:
        filename = f"{current.name.replace(' ', '_') or 'project'}.json"
        st.download_button(
            "Download project JSON",
            data=json.dumps(current.to_dict(), indent=2, ensure_ascii=False),
            file_name=filename,
            mime="application/json",
        )
    with col_load:
        uploaded = st.file_uploader("Load project JSON", type=["json"], key="settings_load_json")
        if uploaded:
            set_project(project_from_dict(json.loads(uploaded.read())))
            st.success("Project loaded.")
            st.rerun()

    st.markdown("**Packaging note**")
    st.write("Package later with PyInstaller: `pyinstaller --noconfirm --onefile --add-data \"templates;templates\" app.py`.")


def main() -> None:
    st.title("WAGO CODESYS GVL Generator")
    st.caption("Local-first IO import, validation, and Structured Text generation.")
    tabs = st.tabs(["Import", "Mapping", "Signals", "Hardware Library", "Hardware", "Validation", "Generate", "Settings"])
    with tabs[0]:
        import_tab()
    with tabs[1]:
        mapping_tab()
    with tabs[2]:
        signals_tab()
    with tabs[3]:
        hardware_library_tab()
    with tabs[4]:
        hardware_tab()
    with tabs[5]:
        validation_tab()
    with tabs[6]:
        generate_tab()
    with tabs[7]:
        settings_tab()


if __name__ == "__main__":
    main()
