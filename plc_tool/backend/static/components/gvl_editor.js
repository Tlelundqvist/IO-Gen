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
    linkSignalId: null,
    linkOptions: [],
    renamingGVL: false,
    gvlNameDraft: "",
    gvlNameError: "",
    showDeleteGVLModal: false,
    gvlDeleteStats: null,
    gvlDeleteConfirmText: "",
    compactTable: typeof window !== "undefined" ? window.innerWidth < 1024 : false,
    showMoreColumns: false,
    editFieldOrder: ["system", "component_identifier", "name", "signal_type", "plc_data_type", "address", "normal_state", "engineering_unit"],
    currentPage: 1,
    pageSize: 100,
    dragSignalId: null,
    selectedCell: null,
    fillPreview: null,
    fillDrag: null,
    fillDragCleanup: null,
    fillHandleRect: null,
    fillFields: ["system", "component_identifier", "name", "signal_type", "plc_data_type", "normal_state", "engineering_unit"],

    initResponsiveTable() {
      const sync = () => {
        this.compactTable = window.innerWidth < 1024;
        if (!this.compactTable) {
          this.showMoreColumns = true;
        }
        this.positionFillHandle();
      };
      sync();
      window.addEventListener("resize", sync);
      window.addEventListener("scroll", () => this.positionFillHandle(), true);
    },

    showColumn(column) {
      if (!this.compactTable) return true;
      const essential = new Set(["system", "name", "signal_type", "plc_data_type", "address", "actions"]);
      return essential.has(column) || this.showMoreColumns;
    },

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

    totalFilteredSignals() {
      return this.filteredSignals().length;
    },

    pageCount() {
      return Math.max(1, Math.ceil(this.totalFilteredSignals() / this.pageSize));
    },

    clampedPage() {
      return Math.min(Math.max(this.currentPage, 1), this.pageCount());
    },

    paginatedSignals() {
      const page = this.clampedPage();
      if (page !== this.currentPage) {
        this.currentPage = page;
      }
      const rows = this.filteredSignals();
      const start = (page - 1) * this.pageSize;
      return rows.slice(start, start + this.pageSize);
    },

    pageStartIndex() {
      if (this.totalFilteredSignals() === 0) return 0;
      return ((this.clampedPage() - 1) * this.pageSize) + 1;
    },

    pageEndIndex() {
      return Math.min(this.clampedPage() * this.pageSize, this.totalFilteredSignals());
    },

    goToPage(page) {
      this.currentPage = Math.min(Math.max(page, 1), this.pageCount());
    },

    canReorderSignals() {
      return !this.signalFilter && this.pageCount() === 1;
    },

    cellKey(row, field) {
      return `${row.id}:${field}`;
    },

    fillDownUtils() {
      return window.FillDownUtils || {
        parseSuffix: () => null,
        nextFilledValue: (value) => value,
        generateFillRange: (value, count) => Array.from({ length: count }, () => value),
      };
    },

    isFillField(field) {
      return this.fillFields.includes(field);
    },

    activeCellRows(field) {
      if (!this.selectedCell || this.selectedCell.field !== field) return [];
      const rows = this.paginatedSignals();
      const anchorIndex = rows.findIndex((row) => row.id === this.selectedCell.rowId);
      const endIndex = rows.findIndex((row) => row.id === (this.selectedCell.rangeRowId ?? this.selectedCell.rowId));
      if (anchorIndex === -1 || endIndex === -1) return [];
      const start = Math.min(anchorIndex, endIndex);
      const end = Math.max(anchorIndex, endIndex);
      return rows.slice(start, end + 1);
    },

    activateCell(row, field, event = null) {
      if (!this.isFillField(field)) return;
      if (event && event.shiftKey && this.selectedCell && this.selectedCell.field === field) {
        this.selectedCell = {
          rowId: this.selectedCell.rowId,
          field,
          rangeRowId: row.id,
        };
      } else {
        this.selectedCell = { rowId: row.id, field, rangeRowId: row.id };
      }
      this.fillPreview = null;
      this.$nextTick(() => this.positionFillHandle());
    },

    isCellSelected(row, field) {
      return this.activeCellRows(field).some((candidate) => candidate.id === row.id);
    },

    previewRowsForField(field) {
      if (!this.fillPreview || this.fillPreview.field !== field) return [];
      const rows = this.paginatedSignals();
      const originIndex = rows.findIndex((row) => row.id === this.fillPreview.originRowId);
      const targetIndex = rows.findIndex((row) => row.id === this.fillPreview.targetRowId);
      if (originIndex === -1 || targetIndex === -1 || originIndex === targetIndex) return [];
      const start = Math.min(originIndex, targetIndex);
      const end = Math.max(originIndex, targetIndex);
      return rows.slice(start, end + 1);
    },

    isFillPreview(row, field) {
      return this.previewRowsForField(field).some((candidate) => candidate.id === row.id);
    },

    cellAccentClasses(row, field) {
      if (this.isFillPreview(row, field)) {
        return "ring-2 ring-sky-300 ring-inset bg-sky-50";
      }
      if (this.isCellSelected(row, field)) {
        return "ring-2 ring-sky-500 ring-inset";
      }
      return "";
    },

    positionFillHandle() {
      if (!this.selectedCell || !this.isFillField(this.selectedCell.field)) {
        this.fillHandleRect = null;
        return;
      }
      const key = `${this.selectedCell.rowId}:${this.selectedCell.field}`;
      const surface = this.$root;
      const cell = surface ? Array.from(surface.querySelectorAll(`[data-fill-cell="${key}"]`)).find((candidate) => candidate.offsetParent !== null) : null;
      if (!surface || !cell || !this.isCellSelected({ id: this.selectedCell.rowId }, this.selectedCell.field)) {
        this.fillHandleRect = null;
        return;
      }
      const surfaceRect = surface.getBoundingClientRect();
      const cellRect = cell.getBoundingClientRect();
      this.fillHandleRect = {
        left: cellRect.right - surfaceRect.left - 8,
        top: cellRect.bottom - surfaceRect.top - 8,
      };
    },

    hasFillHandle() {
      return Boolean(this.fillHandleRect && this.selectedCell && this.activeCellRows(this.selectedCell.field).length > 0);
    },

    fillHandleStyle() {
      if (!this.fillHandleRect) return "";
      return `left:${this.fillHandleRect.left}px;top:${this.fillHandleRect.top}px;`;
    },

    fillTargetFromPoint(clientX, clientY, field) {
      const elements = document.elementsFromPoint(clientX, clientY);
      const match = elements.find((element) => element.dataset && element.dataset.fillField === field && element.dataset.fillRowId);
      return match ? Number(match.dataset.fillRowId) : null;
    },

    updateFillPreviewFromPoint(clientX, clientY) {
      if (!this.fillDrag) return;
      const targetRowId = this.fillTargetFromPoint(clientX, clientY, this.fillDrag.field);
      if (!targetRowId || targetRowId === this.fillDrag.originRowId) {
        this.fillPreview = null;
        return;
      }
      this.fillPreview = {
        field: this.fillDrag.field,
        originRowId: this.fillDrag.originRowId,
        targetRowId,
      };
    },

    clearFillDrag() {
      if (this.fillDragCleanup) {
        this.fillDragCleanup();
      }
      this.fillDragCleanup = null;
      this.fillDrag = null;
      this.fillPreview = null;
    },

    startFillDrag(event) {
      if (!this.selectedCell) return;
      event.preventDefault();
      event.stopPropagation();
      const move = (moveEvent) => this.updateFillPreviewFromPoint(moveEvent.clientX, moveEvent.clientY);
      const up = async (upEvent) => {
        window.removeEventListener("mousemove", move);
        window.removeEventListener("mouseup", up);
        this.fillDragCleanup = null;
        await this.finishFillDrag(upEvent);
      };
      this.fillDragCleanup = () => {
        window.removeEventListener("mousemove", move);
        window.removeEventListener("mouseup", up);
      };
      this.fillDrag = {
        field: this.selectedCell.field,
        originRowId: this.selectedCell.rowId,
      };
      window.addEventListener("mousemove", move);
      window.addEventListener("mouseup", up);
    },

    async finishFillDrag(event) {
      const preview = this.fillPreview;
      const selectedCell = this.selectedCell;
      const rows = preview ? this.previewRowsForField(preview.field) : [];
      this.clearFillDrag();
      if (!preview || !selectedCell) return;
      if (rows.length < 2) return;
      const originRow = rows.find((row) => row.id === preview.originRowId);
      if (!originRow) return;
      const orderedTargets = rows.filter((row) => row.id !== preview.originRowId);
      const mode = (event.ctrlKey || event.metaKey) ? "copy" : "increment";
      const values = this.fillDownUtils().generateFillRange(String(originRow[preview.field] ?? ""), orderedTargets.length, mode);
      await this.batchUpdateField(orderedTargets, preview.field, (_, index) => values[index]);
      this.selectedCell = {
        rowId: selectedCell.rowId,
        field: selectedCell.field,
        rangeRowId: preview.targetRowId,
      };
      this.$nextTick(() => this.positionFillHandle());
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

    startRenameGVL() {
      this.renamingGVL = true;
      this.gvlNameDraft = this.currentGVL ? this.currentGVL.name : "";
      this.gvlNameError = "";
    },

    cancelRenameGVL() {
      this.renamingGVL = false;
      this.gvlNameDraft = "";
      this.gvlNameError = "";
    },

    async saveGVLName() {
      if (!this.currentGVL) return;
      const name = (this.gvlNameDraft || "").trim();
      if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(name) || name.length > 64) {
        this.gvlNameError = "Use IEC name: letter/underscore first, max 64 chars";
        return;
      }
      const updated = await this.api("PUT", `/api/gvl/gvl/${this.currentGVL.id}`, { name });
      const blocks = this.projectGvlBlocks().map((block) => block.id === updated.id ? updated : block);
      this.gvlBlocksByProject[this.currentProject.id] = blocks;
      this.currentGVL = updated;
      this.cancelRenameGVL();
    },

    async openDeleteGVLModal() {
      if (!this.currentGVL) return;
      this.gvlDeleteStats = await this.api("GET", `/api/gvl/${this.currentGVL.id}/stats`);
      this.gvlDeleteConfirmText = "";
      this.showDeleteGVLModal = true;
    },

    closeDeleteGVLModal() {
      this.showDeleteGVLModal = false;
      this.gvlDeleteStats = null;
      this.gvlDeleteConfirmText = "";
    },

    canDeleteGVL() {
      if (!this.gvlDeleteStats || !this.currentGVL) return false;
      if (this.gvlDeleteStats.signal_count <= 50) return true;
      return this.gvlDeleteConfirmText.trim() === this.currentGVL.name;
    },

    async confirmDeleteGVL() {
      if (!this.currentGVL || !this.canDeleteGVL()) return;
      const deletedId = this.currentGVL.id;
      await this.api("DELETE", `/api/gvl/gvl/${deletedId}`);
      const remaining = this.projectGvlBlocks().filter((block) => block.id !== deletedId);
      this.gvlBlocksByProject[this.currentProject.id] = remaining;
      this.closeDeleteGVLModal();
      if (remaining.length > 0) {
        await this.loadGVL(remaining[0].id);
      } else if (this.currentProject) {
        this.currentGVL = null;
        await this.loadAllSignals();
      } else {
        this.view = "empty";
      }
    },

    startEdit(row, field, event = null) {
      this.activateCell(row, field, event);
      this.edit = { id: row.id, field, original: row[field] ?? "" };
      this.draft = row[field] ?? "";
      this.$nextTick(() => {
        const input = this.$root.querySelector(`[data-edit="${this.cellKey(row, field)}"]`);
        if (input) input.focus();
      });
    },

    editFieldIndex(field) {
      return this.editFieldOrder.indexOf(field);
    },

    isSelectField(field) {
      return ["signal_type", "plc_data_type", "normal_state"].includes(field);
    },

    focusField(rowIndex, field) {
      const rows = this.paginatedSignals();
      const row = rows[rowIndex];
      if (!row) return;
      if (this.isSelectField(field)) {
        this.$nextTick(() => {
          const element = this.$root.querySelector(`[data-nav="${this.cellKey(row, field)}"]`);
          if (element) element.focus();
        });
        return;
      }
      this.startEdit(row, field);
    },

    moveEdit(rowIndex, field, rowDelta = 0, fieldDelta = 0) {
      const fieldIndex = this.editFieldIndex(field);
      if (fieldIndex === -1) return;
      let nextRowIndex = rowIndex + rowDelta;
      let nextFieldIndex = fieldIndex + fieldDelta;
      const rows = this.paginatedSignals();
      const maxSteps = this.editFieldOrder.length * Math.max(rows.length, 1);
      let steps = 0;
      while (steps < maxSteps) {
        while (nextFieldIndex < 0) {
          nextFieldIndex += this.editFieldOrder.length;
          nextRowIndex -= 1;
        }
        while (nextFieldIndex >= this.editFieldOrder.length) {
          nextFieldIndex -= this.editFieldOrder.length;
          nextRowIndex += 1;
        }
        if (!rows[nextRowIndex]) return;
        const nextField = this.editFieldOrder[nextFieldIndex];
        if (this.showColumn(nextField)) {
          this.focusField(nextRowIndex, nextField);
          return;
        }
        nextFieldIndex += fieldDelta >= 0 ? 1 : -1;
        steps += 1;
      }
    },

    async handleEditKeyDown(event, rowIndex, row, field) {
      if (event.key === "Enter" || event.key === "ArrowDown") {
        event.preventDefault();
        await this.commitEdit(row, field);
        this.moveEdit(rowIndex, field, 1, 0);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        await this.commitEdit(row, field);
        this.moveEdit(rowIndex, field, -1, 0);
        return;
      }
      if (event.key === "Tab") {
        event.preventDefault();
        await this.commitEdit(row, field);
        this.moveEdit(rowIndex, field, 0, event.shiftKey ? -1 : 1);
      }
    },

    async handleSelectKeyDown(event, rowIndex, row, field) {
      const saveCurrentField = async () => {
        if (field === "signal_type") {
          await this.saveSignalType(row, row[field]);
          return;
        }
        await this.saveField(row, field, row[field]);
      };
      if (event.key === "Enter" || event.key === "ArrowDown") {
        event.preventDefault();
        await saveCurrentField();
        this.moveEdit(rowIndex, field, 1, 0);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        await saveCurrentField();
        this.moveEdit(rowIndex, field, -1, 0);
        return;
      }
      if (event.key === "Tab") {
        event.preventDefault();
        await saveCurrentField();
        this.moveEdit(rowIndex, field, 0, event.shiftKey ? -1 : 1);
      }
    },

    async commitEdit(row, field) {
      if (!this.edit || this.edit.id !== row.id || this.edit.field !== field) return;
      const oldValue = this.edit.original;
      const newValue = this.draft;
      this.edit = null;
      if (newValue === oldValue) return;

      row[field] = newValue;
      try {
        const updated = await this.api("PUT", `/api/gvl/signals/${row.id}`, { [field]: newValue });
        this.applySignalUpdate(row, updated);
      } catch (error) {
        row[field] = oldValue;
      }
    },

    cancelEdit(row, field) {
      if (!this.edit || this.edit.id !== row.id || this.edit.field !== field) return;
      row[field] = this.edit.original;
      this.edit = null;
    },

    applySignalUpdate(row, payload) {
      if (!row || !payload || typeof payload !== "object") return;
      Object.assign(row, payload);
    },

    async saveField(row, field, value) {
      const oldValue = row[field];
      row[field] = value;
      try {
        const updated = await this.api("PUT", `/api/gvl/signals/${row.id}`, { [field]: value });
        this.applySignalUpdate(row, updated);
      } catch (error) {
        row[field] = oldValue;
      }
    },

    sortedSelectedRows() {
      return this.signals.filter((signal) => this.selectedSignalIds.includes(signal.id));
    },

    async batchUpdateField(rows, field, valueFactory) {
      if (!this.currentGVL || rows.length === 0) return;
      const previous = rows.map((row) => ({ id: row.id, value: row[field] }));
      const updates = rows.map((row, index) => {
        const value = valueFactory(row, index);
        row[field] = value;
        return { signal_id: row.id, field, value };
      });
      try {
        const updatedRows = await this.api("PUT", `/api/gvl/gvl/${this.currentGVL.id}/signals/batch`, { updates });
        const updatedById = new Map(updatedRows.map((row) => [row.id, row]));
        rows.forEach((row) => {
          const payload = updatedById.get(row.id);
          if (payload) this.applySignalUpdate(row, payload);
        });
      } catch (error) {
        previous.forEach((item) => {
          const row = rows.find((candidate) => candidate.id === item.id);
          if (row) row[field] = item.value;
        });
      }
    },

    async fillDown(field) {
      const cellRows = this.activeCellRows(field);
      if (cellRows.length >= 2) {
        const values = this.fillDownUtils().generateFillRange(String(cellRows[0][field] ?? ""), cellRows.length - 1, "copy");
        await this.batchUpdateField(cellRows.slice(1), field, (_, index) => values[index]);
        return;
      }
      const rows = this.sortedSelectedRows();
      if (rows.length < 2) return;
      const value = rows[0][field] ?? "";
      await this.batchUpdateField(rows.slice(1), field, () => value);
    },

    async incrementDown(field) {
      const cellRows = this.activeCellRows(field);
      if (cellRows.length >= 2) {
        const values = this.fillDownUtils().generateFillRange(String(cellRows[0][field] ?? ""), cellRows.length - 1, "increment");
        await this.batchUpdateField(cellRows.slice(1), field, (_, index) => values[index]);
        return;
      }
      const rows = this.sortedSelectedRows();
      if (rows.length < 2) return;
      const values = this.fillDownUtils().generateFillRange(String(rows[0][field] ?? ""), rows.length - 1, "increment");
      if (values.every((value) => value === String(rows[0][field] ?? ""))) {
        await this.fillDown(field);
        return;
      }
      await this.batchUpdateField(rows.slice(1), field, (_, index) => values[index]);
    },

    async toggleAddressLock(row) {
      const oldValue = Boolean(row.address_locked);
      row.address_locked = !oldValue;
      try {
        const updated = await this.api("PATCH", `/api/gvl/signals/${row.id}/lock-address`, {
          address_locked: row.address_locked,
        });
        this.applySignalUpdate(row, updated);
      } catch (error) {
        row.address_locked = oldValue;
      }
    },

    signalAssignment(row) {
      return this.hardwareAssignments.find((assignment) => assignment.signal_id === row.id) || null;
    },

    signalCanUseCard(row, card) {
      if (row.signal_type !== card.signal_type) return false;
      if (!row.analog_signal_type || !card.analog_signal_type) return true;
      return String(row.analog_signal_type).toLowerCase() === String(card.analog_signal_type).toLowerCase();
    },

    availableChannelsForSignal(row) {
      return this.hardwareCards
        .filter((card) => this.signalCanUseCard(row, card))
        .flatMap((card) => Array.from({ length: Number(card.channel_count) }, (_, channelIndex) => {
          const assignment = this.assignmentFor(card, channelIndex);
          if (assignment && assignment.signal_id !== row.id) return null;
          return {
            id: `${card.id}:${channelIndex}`,
            card_id: card.id,
            channel_index: channelIndex,
            label: `${card.io_name || card.card_type} / Ch ${channelIndex}`,
          };
        }).filter(Boolean));
    },

    openLinkPicker(row) {
      this.linkSignalId = row.id;
      this.linkOptions = this.availableChannelsForSignal(row);
    },

    closeLinkPicker() {
      this.linkSignalId = null;
      this.linkOptions = [];
    },

    async attachSignalToChannel(row, option) {
      await this.api("POST", `/api/hardware/cards/${option.card_id}/assignments`, {
        channel_index: option.channel_index,
        signal_id: row.id,
      });
      await this.refreshProjectSignals();
      await this.loadProjectHardwareContext();
      this.closeLinkPicker();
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
          this.currentPage = this.clampedPage();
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
        const updated = await this.api("PUT", `/api/gvl/signals/${row.id}`, {
          signal_type: row.signal_type,
          plc_data_type: row.plc_data_type,
          normal_state: row.normal_state,
        });
        this.applySignalUpdate(row, updated);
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
      this.currentPage = this.pageCount();
      this.startEdit(signal, "name");
    },

    async removeSignal(row) {
      this.openConfirmModal({
        title: "Delete signal",
        message: `Delete signal "${row.name}"?`,
        confirmLabel: "Delete",
        danger: true,
        onConfirm: async () => {
          const oldSignals = [...this.signals];
          this.signals = this.signals.filter((signal) => signal.id !== row.id);
          try {
            await this.api("DELETE", `/api/gvl/signals/${row.id}`);
            this.selectedSignalIds = this.selectedSignalIds.filter((id) => id !== row.id);
            await this.loadProjectHardwareContext();
            this.currentPage = this.clampedPage();
          } catch (error) {
            this.signals = oldSignals;
          }
        },
      });
    },

    async deleteSelected() {
      if (this.selectedSignalIds.length === 0) return;
      if (this.edit) return;
      const count = this.selectedSignalIds.length;
      this.openConfirmModal({
        title: "Delete selected signals",
        message: `Delete ${count} signal${count !== 1 ? "s" : ""}?`,
        confirmLabel: "Delete",
        danger: true,
        onConfirm: async () => {
          const ids = [...this.selectedSignalIds];
          this.signals = this.signals.filter((s) => !ids.includes(s.id));
          this.selectedSignalIds = [];
          await Promise.all(ids.map((id) => this.api("DELETE", `/api/gvl/signals/${id}`)));
          await this.loadProjectHardwareContext();
          this.currentPage = this.clampedPage();
        },
      });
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
      this.currentPage = this.pageCount();
    },

    handleKeyDown(event) {
      if (this.edit) return;
      if (document.activeElement && ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
      if (event.key === "Delete" && this.selectedSignalIds.length > 0) {
        event.preventDefault();
        this.deleteSelected();
      }
      if ((event.ctrlKey || event.metaKey) && event.key === "d" && (this.selectedSignalIds.length > 0 || (this.selectedCell && this.activeCellRows(this.selectedCell.field).length > 1))) {
        event.preventDefault();
        if (event.shiftKey) {
          this.duplicateSelected();
          return;
        }
        this.fillDown(this.selectedCell ? this.selectedCell.field : this.fillField);
      }
    },

    dragStart(signalId) {
      if (!this.canReorderSignals()) return;
      this.dragSignalId = signalId;
    },

    async dropRow(targetSignalId) {
      if (!this.canReorderSignals() || this.dragSignalId === null || this.dragSignalId === targetSignalId) {
        this.dragSignalId = null;
        return;
      }
      const oldSignals = [...this.signals];
      const fromIndex = this.signals.findIndex((signal) => signal.id === this.dragSignalId);
      const toIndex = this.signals.findIndex((signal) => signal.id === targetSignalId);
      if (fromIndex === -1 || toIndex === -1) {
        this.dragSignalId = null;
        return;
      }
      const [moved] = this.signals.splice(fromIndex, 1);
      this.signals.splice(toIndex, 0, moved);
      this.dragSignalId = null;
      await this.persistSortOrder(oldSignals);
    },

    async persistSortOrder(oldSignals) {
      try {
        await this.api("POST", `/api/gvl/${this.currentGVL.id}/signals/reorder`, {
          order: this.signals.map((signal, index) => {
            signal.sort_order = index;
            return signal.id;
          }),
        });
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

    async importParsedAddresses() {
      if (!this.currentGVL || !this.stText.trim()) return;
      const result = await this.api("POST", `/api/gvl/gvl/${this.currentGVL.id}/signals/import-st-addresses`, {
        text: this.stText,
      });
      await this.loadGVL(this.currentGVL.id);
      this.showToast(`Updated ${result.matched} address${result.matched !== 1 ? "es" : ""}`, "success");
      this.closePaste();
    },

    async importCSV(file) {
      if (!this.currentGVL || !file) return;
      const formData = new FormData();
      formData.append("file", file);
      const loadingKey = `signal-import:${this.currentGVL.id}`;
      this.startLoading(loadingKey, { blocking: true });
      this.saveStatus = "Saving";
      try {
        const response = await fetch(`/api/gvl/gvl/${this.currentGVL.id}/signals/import-csv`, {
          method: "POST",
          body: formData,
        });
        if (!response.ok) {
          const data = await response.json().catch(() => ({}));
          this.saveStatus = "Error";
          this.showBanner((data.detail || "Import failed"), "error");
          return;
        }
        const imported = await response.json();
        this.signals = [...this.signals, ...imported];
        this.saveStatus = "Saved";
        this.showToast(`Imported ${imported.length} signal${imported.length !== 1 ? "s" : ""}`, "success");
      } finally {
        this.endLoading(loadingKey);
      }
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
      this.modbusRows = await this.api("GET", `/api/modbus/${this.currentGVL.id}`, undefined, { loadingKey: `modbus:open:${this.currentGVL.id}` });
      this.showModbusPanel = true;
    },

    async autoAssignModbus() {
      if (!this.currentGVL) return;
      this.modbusRows = await this.api("POST", `/api/modbus/${this.currentGVL.id}/auto`, undefined, {
        loadingKey: `modbus:auto:${this.currentGVL.id}`,
        blocking: true,
        successMessage: "Modbus addresses assigned",
      });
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
