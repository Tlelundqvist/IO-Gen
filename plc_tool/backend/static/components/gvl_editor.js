function gvlEditor() {
  return {
    typeOptions: ["DI", "DO", "AI", "AO", "INTERNAL"],
    dataTypeOptions: ["BOOL", "INT", "DINT", "DWORD", "REAL", "STRING"],
    stateOptions: ["", "NO", "NC"],
    edit: null,
    draft: "",
    dragIndex: null,
    showPasteModal: false,
    stText: "",
    parsedSignals: [],
    showModulePicker: false,
    modulePrefix: "",
    showCodeModal: false,
    generatedCode: "",
    showModbusPanel: false,
    modbusRows: [],
    modbusEdit: null,
    modbusDraft: {},
    fillField: "system",
    signalFilter: "",

    filteredSignals() {
      if (!this.signalFilter) return this.signals;
      const q = this.signalFilter.toLowerCase();
      return this.signals.filter((s) =>
        (s.name || "").toLowerCase().includes(q) ||
        (s.description || "").toLowerCase().includes(q) ||
        (s.system || "").toLowerCase().includes(q) ||
        (s.signal_type || "").toLowerCase().includes(q)
      );
    },

    cellKey(row, field) {
      return `${row.id}:${field}`;
    },

    isSelected(row) {
      return this.selectedSignalIds.includes(row.id);
    },

    toggleSelected(row) {
      if (this.isSelected(row)) {
        this.selectedSignalIds = this.selectedSignalIds.filter((id) => id !== row.id);
      } else {
        this.selectedSignalIds = [...this.selectedSignalIds, row.id];
      }
    },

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

    hasErrors(row) {
      return this.validationErrors(row).length > 0;
    },

    errorText(row) {
      return this.validationErrors(row).join(", ");
    },

    namingWarning(row) {
      if (!row.name || !row.signal_type) return "";
      const prefixMap = { DI: "DI_", DO: "DO_", AI: "AI_", AO: "AO_" };
      const expected = prefixMap[row.signal_type];
      if (!expected) return "";
      if (!row.name.toUpperCase().startsWith(expected)) {
        return `Name should start with ${expected}`;
      }
      return "";
    },

    startEdit(row, field) {
      this.edit = { id: row.id, field, original: row[field] ?? "" };
      this.draft = row[field] ?? "";
      this.$nextTick(() => {
        const input = this.$root.querySelector(`[data-edit="${this.cellKey(row, field)}"]`);
        if (input) input.focus();
      });
    },

    async commitEdit(row, field) {
      if (!this.edit || this.edit.id !== row.id || this.edit.field !== field) return;
      const oldValue = this.edit.original;
      const newValue = this.draft;
      this.edit = null;
      if (newValue === oldValue) return;

      row[field] = newValue;
      try {
        await this.api("PUT", `/api/gvl/signals/${row.id}`, { [field]: newValue });
      } catch (error) {
        row[field] = oldValue;
      }
    },

    cancelEdit(row, field) {
      if (!this.edit || this.edit.id !== row.id || this.edit.field !== field) return;
      row[field] = this.edit.original;
      this.edit = null;
    },

    async saveField(row, field, value) {
      const oldValue = row[field];
      row[field] = value;
      try {
        await this.api("PUT", `/api/gvl/signals/${row.id}`, { [field]: value });
      } catch (error) {
        row[field] = oldValue;
      }
    },

    sortedSelectedRows() {
      return this.signals.filter((signal) => this.selectedSignalIds.includes(signal.id));
    },

    async fillDown(field) {
      const rows = this.sortedSelectedRows();
      if (rows.length < 2) return;
      const value = rows[0][field] ?? "";
      await Promise.all(rows.slice(1).map((row) => {
        row[field] = value;
        return this.api("PUT", `/api/gvl/signals/${row.id}`, { [field]: value });
      }));
    },

    async incrementDown(field) {
      const rows = this.sortedSelectedRows();
      if (rows.length < 2) return;
      const first = String(rows[0][field] ?? "");
      const match = first.match(/^(.*?)(\d+)$/);
      if (!match) {
        await this.fillDown(field);
        return;
      }
      const prefix = match[1];
      const start = Number(match[2]);
      const width = match[2].length;
      await Promise.all(rows.map((row, index) => {
        const value = `${prefix}${String(start + index).padStart(width, "0")}`;
        row[field] = value;
        return this.api("PUT", `/api/gvl/signals/${row.id}`, { [field]: value });
      }));
    },

    plcOptions() {
      const values = [...new Set(this.hardwareCards.map((card) => card.plc_name || "n/a"))];
      return values.length ? values : ["n/a"];
    },

    plcLocationOptions() {
      const values = [...new Set(this.hardwareCards.map((card) => card.plc_location || "n/a"))];
      return values.length ? values : ["n/a"];
    },

    ioCardOptions() {
      const values = [...new Set(this.hardwareCards.map((card) => card.io_name || `R${card.rack}S${card.slot}`))];
      return values.length ? values : ["n/a"];
    },

    channelOptionsFor(row) {
      const card = this.hardwareCards.find((item) => (item.io_name || `R${item.rack}S${item.slot}`) === row.io_card_identifier);
      if (!card) return ["n/a"];
      return Array.from({ length: Number(card.channel_count) }, (_, index) => String(index));
    },

    async moveSignalToGVL(row, gvlBlockId) {
      const old = row.gvl_block_id;
      row.gvl_block_id = Number(gvlBlockId);
      try {
        await this.api("PUT", `/api/gvl/signals/${row.id}`, { gvl_block_id: row.gvl_block_id });
        if (this.currentGVL) {
          this.signals = this.signals.filter((signal) => signal.id !== row.id);
        }
      } catch (error) {
        row.gvl_block_id = old;
      }
    },

    focusNext(rowIndex, fieldIndex) {
      const fields = ["name", "signal_type", "plc_data_type", "address", "normal_state", "engineering_unit"];
      const nextFieldIndex = fieldIndex + 1;
      const nextRow = nextFieldIndex >= fields.length ? rowIndex + 1 : rowIndex;
      const nextField = fields[nextFieldIndex >= fields.length ? 0 : nextFieldIndex];
      if (!this.signals[nextRow]) return;
      this.startEdit(this.signals[nextRow], nextField);
    },

    dataTypeOptionsFor(row) {
      if (row.signal_type === "DI" || row.signal_type === "DO") return ["BOOL"];
      if (row.signal_type === "AI") return ["INT", "UINT", "WORD", "DINT", "REAL"];
      if (row.signal_type === "AO") return ["REAL", "INT", "UINT", "WORD"];
      return ["BOOL", "INT", "DINT", "DWORD", "REAL", "STRING"];
    },

    async saveSignalType(row, value) {
      const oldType = row.signal_type;
      const oldDataType = row.plc_data_type;
      row.signal_type = value;
      const options = this.dataTypeOptionsFor(row);
      if (!options.includes(row.plc_data_type)) {
        row.plc_data_type = options[0];
      }
      if (row.signal_type !== "DI" && row.signal_type !== "DO") {
        row.normal_state = "";
      }
      try {
        await this.api("PUT", `/api/gvl/signals/${row.id}`, {
          signal_type: row.signal_type,
          plc_data_type: row.plc_data_type,
          normal_state: row.normal_state,
        });
      } catch (error) {
        row.signal_type = oldType;
        row.plc_data_type = oldDataType;
      }
    },

    async addBlankSignal() {
      const targetGVL = this.currentGVL || (this.projectGvlBlocks ? this.projectGvlBlocks()[0] : null);
      if (!targetGVL) return;
      const signal = await this.api("POST", `/api/gvl/gvl/${targetGVL.id}/signals`, {
        name: "NewSignal",
        plc_data_type: "BOOL",
        signal_type: "DI",
        sort_order: this.signals.length,
      });
      this.signals.push(signal);
      this.startEdit(signal, "name");
    },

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

    async deleteSelected() {
      if (this.selectedSignalIds.length === 0) return;
      if (this.edit) return;
      const count = this.selectedSignalIds.length;
      if (!confirm(`Delete ${count} signal${count !== 1 ? "s" : ""}?`)) return;
      const ids = [...this.selectedSignalIds];
      this.signals = this.signals.filter((s) => !ids.includes(s.id));
      this.selectedSignalIds = [];
      await Promise.all(ids.map((id) => this.api("DELETE", `/api/gvl/signals/${id}`)));
      await this.loadProjectHardwareContext();
    },

    async duplicateSelected() {
      if (this.selectedSignalIds.length === 0 || !this.currentGVL) return;
      const rows = this.sortedSelectedRows();
      const created = [];
      for (const row of rows) {
        const base = row.name.replace(/_copy(\d+)?$/, "");
        const existing = this.signals.map((s) => s.name);
        let suffix = 1;
        let newName = `${base}_copy`;
        while (existing.includes(newName) || created.some((s) => s.name === newName)) {
          newName = `${base}_copy${suffix++}`;
        }
        const signal = await this.api("POST", `/api/gvl/gvl/${this.currentGVL.id}/signals`, {
          name: newName,
          signal_type: row.signal_type,
          plc_data_type: row.plc_data_type,
          description: row.description,
          system: row.system,
          engineering_unit: row.engineering_unit,
          sort_order: this.signals.length + created.length,
        });
        created.push(signal);
      }
      this.signals = [...this.signals, ...created];
      this.selectedSignalIds = created.map((s) => s.id);
    },

    handleKeyDown(event) {
      if (this.edit) return;
      if (document.activeElement && ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      if (event.key === "Delete" && this.selectedSignalIds.length > 0) {
        event.preventDefault();
        this.deleteSelected();
      }
      if ((event.ctrlKey || event.metaKey) && event.key === "d" && this.selectedSignalIds.length > 0) {
        event.preventDefault();
        this.duplicateSelected();
      }
    },

    dragStart(index) {
      this.dragIndex = index;
    },

    async dropRow(index) {
      if (this.dragIndex === null || this.dragIndex === index) {
        this.dragIndex = null;
        return;
      }
      const oldSignals = [...this.signals];
      const [moved] = this.signals.splice(this.dragIndex, 1);
      this.signals.splice(index, 0, moved);
      this.dragIndex = null;
      await this.persistSortOrder(oldSignals);
    },

    async persistSortOrder(oldSignals) {
      const updates = this.signals.map((signal, index) => {
        signal.sort_order = index;
        return this.api("PUT", `/api/gvl/signals/${signal.id}`, { sort_order: index });
      });
      try {
        await Promise.all(updates);
      } catch (error) {
        this.signals = oldSignals;
      }
    },

    async parseST() {
      const parsed = await this.api("POST", "/api/gvl/parse-st", { text: this.stText });
      this.parsedSignals = parsed;
    },

    async addParsedSignals() {
      if (!this.currentGVL || this.parsedSignals.length === 0) return;
      const signals = this.parsedSignals.map((signal, index) => ({
        ...signal,
        sort_order: this.signals.length + index,
      }));
      const created = await this.api("POST", `/api/gvl/gvl/${this.currentGVL.id}/signals/batch`, { signals });
      this.signals = [...this.signals, ...created];
      this.closePaste();
    },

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

    async exportCODESYS() {
      if (!this.currentGVL) return;
      const response = await fetch(`/api/gvl/${this.currentGVL.id}/codesys-xml`);
      if (!response.ok) {
        this.showToast("Export failed", "error");
        return;
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${this.currentGVL.name}.xml`;
      a.click();
      URL.revokeObjectURL(url);
    },

    closePaste() {
      this.showPasteModal = false;
      this.stText = "";
      this.parsedSignals = [];
    },

    async openModulePicker() {
      this.modules = await this.api("GET", "/api/modules");
      this.modulePrefix = this.currentGVL ? this.currentGVL.name : "";
      this.showModulePicker = true;
    },

    async instantiateModule(module) {
      if (!this.currentGVL) return;
      await this.api("POST", `/api/modules/${module.id}/instantiate`, {
        gvl_block_id: this.currentGVL.id,
        prefix: this.modulePrefix || module.name.replace(/^FB_/, ""),
      });
      await this.loadGVL(this.currentGVL.id);
      this.showModulePicker = false;
    },

    async generateGVL() {
      if (!this.currentGVL) return;
      const result = await this.api("POST", `/api/generate/gvl/${this.currentGVL.id}`);
      this.generatedCode = result.code || result.gvl || "";
      this.showCodeModal = true;
    },

    copyCode() {
      navigator.clipboard.writeText(this.generatedCode);
    },

    async downloadIoTest() {
      if (!this.currentGVL) return;
      window.location.href = `/api/reports/gvl/${this.currentGVL.id}/io-test`;
    },

    async openModbus() {
      if (!this.currentGVL) return;
      this.modbusRows = await this.api("GET", `/api/modbus/${this.currentGVL.id}`);
      this.showModbusPanel = true;
    },

    async autoAssignModbus() {
      if (!this.currentGVL) return;
      this.modbusRows = await this.api("POST", `/api/modbus/${this.currentGVL.id}/auto`);
    },

    signalName(signalId) {
      const signal = this.signals.find((item) => item.id === signalId);
      return signal ? signal.name : "";
    },

    modbusSummary() {
      const types = ["HR", "IR", "CO", "DI"];
      return types.map((type) => {
        const rows = this.modbusRows.filter((r) => r.register_type === type);
        if (rows.length === 0) return null;
        const addresses = rows.map((r) => Number(r.register_address));
        const min = Math.min(...addresses);
        const max = Math.max(...addresses);
        return { type, count: rows.length, min, max };
      }).filter(Boolean);
    },

    async saveModbusField(row, field, value) {
      const oldValue = row[field];
      const oldManual = row.manual;
      row[field] = field === "register_address" ? Number(value) : value;
      row.manual = true;
      try {
        await this.api("PUT", `/api/modbus/mapping/${row.id}`, {
          register_type: row.register_type,
          register_address: Number(row.register_address),
          data_type: row.data_type,
          manual: true,
        });
      } catch (error) {
        row[field] = oldValue;
        row.manual = oldManual;
      }
    },

    exportModbusCsv() {
      if (!this.currentGVL) return;
      window.location.href = `/api/modbus/${this.currentGVL.id}/export`;
    },
  };
}
