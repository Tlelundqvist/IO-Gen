function hardwarePanel() {
  return {
    cardForm: {
      plc_name: "PLC1",
      plc_location: "n/a",
      io_name: "",
      manufacturer: "WAGO",
      card_type: "750-430",
      description: "",
      rack: 0,
      slot: 0,
      channel_count: 8,
      process_input_bytes: 0,
      process_output_bytes: 0,
      data_input_offset_bytes: 0,
      data_output_offset_bytes: 0,
      manual_input_address_base: "",
      manual_output_address_base: "",
      signal_type: "DI",
      analog_signal_type: "",
    },
    selectedDefinition: null,
    selectedCardId: null,
    selectedPlc: "PFC200",
    plcModels: ["PFC200", "750-8212", "750-8213", "750-8202", "750-352 Coupler", "750-362 Coupler"],
    signalTypes: ["DI", "DO", "AI", "AO", "COMM", "MEASURE", "SYSTEM"],
    analogTypes: ["", "4-20mA", "0-10V", "0-20mA", "+/-10V", "PT100", "PT1000", "PT100/PT1000", "Thermocouple"],
    selectedLibraryKey: "",
    librarySearch: "",
    libraryTypeFilter: "",
    showCustomModule: false,
    createSignalDrafts: {},
    draggedCardId: null,
    dragOverCardId: null,

    async refreshHardware() {
      if (!this.currentGVL) return;
      this.hardwareCards = await this.api("GET", `/api/hardware/gvl/${this.currentGVL.id}/cards`);
      this.hardwareAssignments = await this.api("GET", `/api/hardware/gvl/${this.currentGVL.id}/assignments`);
      const selectedStillExists = this.hardwareCards.some((card) => card.id === this.selectedCardId);
      if ((!this.selectedCardId || !selectedStillExists) && this.hardwareCards.length) {
        this.selectedCardId = this.hardwareCards[0].id;
      }
      if (!this.hardwareCards.length) {
        this.selectedCardId = null;
      }
    },

    async addCard() {
      if (!this.currentGVL) return;
      await this.api("POST", `/api/hardware/gvl/${this.currentGVL.id}/cards`, {
        ...this.cardForm,
        rack: Number(this.cardForm.rack),
        slot: Number(this.cardForm.slot),
        channel_count: Number(this.cardForm.channel_count),
        process_input_bytes: Number(this.cardForm.process_input_bytes),
        process_output_bytes: Number(this.cardForm.process_output_bytes),
        data_input_offset_bytes: Number(this.cardForm.data_input_offset_bytes),
        data_output_offset_bytes: Number(this.cardForm.data_output_offset_bytes),
      });
      await this.refreshHardware();
      if (this.hardwareCards.length) {
        this.selectedCardId = this.hardwareCards[this.hardwareCards.length - 1].id;
      }
      this.cardForm.slot = this.nextSlot();
      this.cardForm.io_name = "";
      this.cardForm.process_input_bytes = 0;
      this.cardForm.process_output_bytes = 0;
      this.cardForm.data_input_offset_bytes = 0;
      this.cardForm.data_output_offset_bytes = 0;
      this.cardForm.manual_input_address_base = "";
      this.cardForm.manual_output_address_base = "";
      this.showCustomModule = false;
    },

    applyLibraryDefinition(key) {
      this.selectedLibraryKey = key;
      const definition = this.hardwareLibrary.find((item) => this.libraryKey(item) === key);
      if (!definition) return;
      this.selectedDefinition = definition;
      this.cardForm = {
        ...this.cardForm,
        manufacturer: definition.manufacturer,
        card_type: definition.card_type,
        description: definition.description,
        channel_count: definition.channel_count,
        process_input_bytes: definition.process_input_bytes || 0,
        process_output_bytes: definition.process_output_bytes || 0,
        data_input_offset_bytes: definition.data_input_offset_bytes || 0,
        data_output_offset_bytes: definition.data_output_offset_bytes || 0,
        manual_input_address_base: "",
        manual_output_address_base: "",
        signal_type: definition.signal_type,
        analog_signal_type: definition.analog_signal_type || "",
      };
    },

    filteredLibrary() {
      const term = this.librarySearch.trim().toLowerCase();
      return this.hardwareLibrary
        .filter((definition) => !this.libraryTypeFilter || definition.signal_type === this.libraryTypeFilter)
        .filter((definition) => {
          if (!term) return true;
          const haystack = [
            definition.manufacturer,
            definition.card_type,
            definition.description,
            definition.signal_type,
            definition.analog_signal_type,
          ].join(" ").toLowerCase().replace(/[^a-z0-9]+/g, " ");
          const needles = term.replace(/[^a-z0-9]+/g, " ").split(" ").filter(Boolean);
          return needles.every((needle) => haystack.includes(needle));
        })
        .sort((a, b) => `${a.signal_type} ${a.card_type}`.localeCompare(`${b.signal_type} ${b.card_type}`));
    },

    addDefinition(definition) {
      this.selectedLibraryKey = this.libraryKey(definition);
      this.applyLibraryDefinition(this.selectedLibraryKey);
      this.addCard();
    },

    libraryKey(definition) {
      return `${definition.manufacturer}|${definition.card_type}|${definition.analog_signal_type || ""}`;
    },

    async removeCard(card) {
      const cardIndex = this.hardwareCards.findIndex((item) => item.id === card.id);
      const fallback = this.hardwareCards[cardIndex + 1] || this.hardwareCards[cardIndex - 1] || null;
      if (this.selectedCardId === card.id) {
        this.selectedCardId = fallback ? fallback.id : null;
      }
      this.hardwareCards = this.hardwareCards.filter((item) => item.id !== card.id);
      try {
        await this.api("DELETE", `/api/hardware/cards/${card.id}`);
      } catch (error) {
        if (!String(error.message || "").includes("not found")) {
          throw error;
        }
      } finally {
        await this.refreshHardware();
        await this.refreshProjectSignals();
        this.view = "hardware";
      }
    },

    selectCard(card) {
      this.selectedCardId = card.id;
    },

    startRackDrag(card, event) {
      this.draggedCardId = card.id;
      this.dragOverCardId = card.id;
      this.selectedCardId = card.id;
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", String(card.id));
      }
    },

    overRackCard(card, event) {
      if (!this.draggedCardId || this.draggedCardId === card.id) return;
      event.preventDefault();
      this.dragOverCardId = card.id;
      if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
    },

    async dropRackCard(targetCard, event) {
      event.preventDefault();
      const draggedId = Number(this.draggedCardId || event.dataTransfer?.getData("text/plain"));
      this.draggedCardId = null;
      this.dragOverCardId = null;
      if (!draggedId || !targetCard || draggedId === targetCard.id) return;
      const ordered = this.orderedCards();
      const fromIndex = ordered.findIndex((card) => card.id === draggedId);
      const toIndex = ordered.findIndex((card) => card.id === targetCard.id);
      if (fromIndex < 0 || toIndex < 0 || fromIndex === toIndex) return;
      await this.moveCardToSlot(ordered[fromIndex], toIndex);
    },

    clearRackDrag() {
      this.draggedCardId = null;
      this.dragOverCardId = null;
    },

    async moveCardToSlot(card, targetSlot) {
      if (!card) return;
      const oldCards = this.hardwareCards.map((item) => ({ ...item }));
      const ordered = this.orderedCards();
      const moving = ordered.find((item) => item.id === card.id);
      if (!moving) return;
      const next = ordered.filter((item) => item.id !== card.id);
      next.splice(Math.max(0, Math.min(Number(targetSlot), next.length)), 0, moving);
      next.forEach((item, index) => {
        const existing = this.hardwareCards.find((candidate) => candidate.id === item.id);
        if (existing) existing.slot = index;
      });
      this.selectedCardId = card.id;
      try {
        await this.api("PUT", `/api/hardware/cards/${card.id}`, { slot: Number(targetSlot) });
        await this.refreshHardware();
        await this.refreshProjectSignals();
      } catch (error) {
        this.hardwareCards = oldCards;
      }
    },

    selectedCard() {
      return this.hardwareCards.find((card) => card.id === this.selectedCardId) || null;
    },

    cardTitle(card) {
      if (!card) return "";
      return card.io_name || card.card_type || `Slot ${card.slot}`;
    },

    cardSubtitle(card) {
      if (!card) return "";
      const analog = card.analog_signal_type ? `, ${card.analog_signal_type}` : "";
      return `${card.card_type} - ${card.signal_type}${analog} - ${card.channel_count} ch`;
    },

    cardLocation(card) {
      if (!card) return "";
      return `${card.plc_name || "n/a"} / ${card.plc_location || "n/a"} / slot ${card.slot}`;
    },

    isAnalogCard(card) {
      return card && (card.signal_type === "AI" || card.signal_type === "AO");
    },

    assignedCount(card) {
      if (!card) return 0;
      return this.hardwareAssignments.filter((assignment) => assignment.card_id === card.id).length;
    },

    cardUtilizationText(card) {
      if (!card) return "";
      return `${this.assignedCount(card)}/${card.channel_count}`;
    },

    cardUtilizationColor(card) {
      if (!card || Number(card.channel_count) <= 0) return "text-zinc-400";
      const pct = this.assignedCount(card) / Number(card.channel_count);
      if (pct >= 1) return "text-red-600 font-semibold";
      if (pct >= 0.8) return "text-amber-600 font-semibold";
      return "text-zinc-500";
    },

    cardWidth(card) {
      if (!card || Number(card.channel_count) <= 0) return 0;
      return card.signal_type === "DI" || card.signal_type === "DO"
        ? Math.ceil(Number(card.channel_count) / 8)
        : Number(card.channel_count);
    },

    orderedCards() {
      return [...this.hardwareCards].sort((a, b) => (Number(a.rack) - Number(b.rack)) || (Number(a.slot) - Number(b.slot)) || (Number(a.id) - Number(b.id)));
    },

    processImageOrder(direction) {
      const activeTypes = direction === "input" ? ["AI", "DI", "COMM", "MEASURE"] : ["AO", "DO", "COMM", "MEASURE"];
      return this.orderedCards()
        .filter((card) => activeTypes.includes(card.signal_type));
    },

    defaultProcessInputBytes(card) {
      if (!card || Number(card.channel_count) <= 0) return 0;
      if (card.signal_type === "DI") return Math.ceil(Number(card.channel_count) / 8);
      if (card.signal_type === "AI") return Number(card.channel_count) * 2;
      return 0;
    },

    defaultProcessOutputBytes(card) {
      if (!card || Number(card.channel_count) <= 0) return 0;
      if (card.signal_type === "DO") return Math.ceil(Number(card.channel_count) / 8);
      if (card.signal_type === "AO") return Number(card.channel_count) * 2;
      return 0;
    },

    resolvedProcessInputBytes(card) {
      return Number(card?.process_input_bytes) > 0 ? Number(card.process_input_bytes) : this.defaultProcessInputBytes(card);
    },

    resolvedProcessOutputBytes(card) {
      return Number(card?.process_output_bytes) > 0 ? Number(card.process_output_bytes) : this.defaultProcessOutputBytes(card);
    },

    resolvedDataInputOffsetBytes(card) {
      return Number(card?.data_input_offset_bytes || 0);
    },

    resolvedDataOutputOffsetBytes(card) {
      return Number(card?.data_output_offset_bytes || 0);
    },

    alignWordBoundary(offset, enabled) {
      return enabled && offset % 2 ? offset + 1 : offset;
    },

    processImageOffsets(card) {
      if (!card || !this.currentProject) return { input_start_byte: null, output_start_byte: null };
      let inputCursor = Number(this.currentProject.input_process_start_byte || 0);
      let outputCursor = Number(this.currentProject.output_process_start_byte || 0);
      let inputStartForCard = null;
      let outputStartForCard = null;

      for (const other of this.processImageOrder("input")) {
        const inputBytes = this.resolvedProcessInputBytes(other);
        if (inputBytes > 0) {
          const inputStart = this.alignWordBoundary(
            inputCursor,
            Boolean(this.currentProject.align_input_word_boundary) && other.signal_type === "AI"
          );
          inputCursor = inputStart + inputBytes;
          if (other.id === card.id) inputStartForCard = inputStart;
        }
      }

      for (const other of this.processImageOrder("output")) {
        const outputBytes = this.resolvedProcessOutputBytes(other);
        if (outputBytes > 0) {
          const outputStart = this.alignWordBoundary(
            outputCursor,
            Boolean(this.currentProject.align_output_word_boundary) && other.signal_type === "AO"
          );
          outputCursor = outputStart + outputBytes;
          if (other.id === card.id) outputStartForCard = outputStart;
        }
      }
      return { input_start_byte: inputStartForCard, output_start_byte: outputStartForCard };
    },

    channelAddress(card, channelIndex) {
      if (!card) return "";
      const manualBase = this.manualAddressBaseForCard(card);
      if (manualBase) {
        return this.deriveManualChannelAddress(manualBase, Number(channelIndex));
      }
      const offsets = this.processImageOffsets(card);
      if (card.signal_type === "DI" && offsets.input_start_byte !== null) {
        const bit = (offsets.input_start_byte + this.resolvedDataInputOffsetBytes(card)) * 8 + Number(channelIndex);
        return `%IX${Math.floor(bit / 8)}.${bit % 8}`;
      }
      if (card.signal_type === "DO" && offsets.output_start_byte !== null) {
        const bit = (offsets.output_start_byte + this.resolvedDataOutputOffsetBytes(card)) * 8 + Number(channelIndex);
        return `%QX${Math.floor(bit / 8)}.${bit % 8}`;
      }
      if (card.signal_type === "AI" && offsets.input_start_byte !== null) {
        const byteOffset = offsets.input_start_byte + this.resolvedDataInputOffsetBytes(card) + (Number(channelIndex) * 2);
        return byteOffset % 2 ? `%IB${byteOffset}` : `%IW${byteOffset / 2}`;
      }
      if (card.signal_type === "AO" && offsets.output_start_byte !== null) {
        const byteOffset = offsets.output_start_byte + this.resolvedDataOutputOffsetBytes(card) + (Number(channelIndex) * 2);
        return byteOffset % 2 ? `%QB${byteOffset}` : `%QW${byteOffset / 2}`;
      }
      return "";
    },

    manualAddressBaseForCard(card) {
      if (!card) return null;
      const signalType = String(card.signal_type || "").toUpperCase();
      if (signalType === "DI" || signalType === "AI") {
        return this.parseManualAddressBase(card.manual_input_address_base);
      }
      if (signalType === "DO" || signalType === "AO") {
        return this.parseManualAddressBase(card.manual_output_address_base);
      }
      return null;
    },

    parseManualAddressBase(address) {
      const text = String(address || "").trim().toUpperCase();
      if (!text) return null;
      const match = text.match(/^%(I|Q)(X|B|W)(\d+)(?:\.(\d))?$/);
      if (!match) return null;
      return {
        area: match[1],
        kind: match[2],
        index: Number(match[3]),
        bit: match[4] === undefined ? null : Number(match[4]),
      };
    },

    deriveManualChannelAddress(base, channelIndex) {
      if (!base) return "";
      if (base.kind === "X") {
        const bitOffset = (base.index * 8) + Number(base.bit || 0) + Number(channelIndex);
        return `%${base.area}X${Math.floor(bitOffset / 8)}.${bitOffset % 8}`;
      }
      if (base.kind === "W") {
        return `%${base.area}W${base.index + Number(channelIndex)}`;
      }
      return `%${base.area}B${base.index + (Number(channelIndex) * 2)}`;
    },

    cardAddressRange(card) {
      if (!card || Number(card.channel_count) <= 0) return "-";
      const first = this.channelAddress(card, 0);
      const last = this.channelAddress(card, Number(card.channel_count) - 1);
      return first === last ? first : `${first} - ${last}`;
    },

    async saveCardField(card, field, value) {
      const oldValue = card[field];
      card[field] = ["rack", "slot", "channel_count", "process_input_bytes", "process_output_bytes", "data_input_offset_bytes", "data_output_offset_bytes"].includes(field)
        ? Number(value)
        : value;
      try {
        await this.api("PUT", `/api/hardware/cards/${card.id}`, { [field]: card[field] });
        await this.refreshHardware();
        if (field === "slot") {
          await this.refreshProjectSignals();
        }
      } catch (error) {
        card[field] = oldValue;
      }
    },

    async applyDefinitionToSelected(key) {
      const card = this.selectedCard();
      const definition = this.hardwareLibrary.find((item) => this.libraryKey(item) === key);
      if (!card || !definition) return;
      Object.assign(card, {
        manufacturer: definition.manufacturer,
        card_type: definition.card_type,
        description: definition.description,
        channel_count: definition.channel_count,
        process_input_bytes: definition.process_input_bytes || 0,
        process_output_bytes: definition.process_output_bytes || 0,
        data_input_offset_bytes: definition.data_input_offset_bytes || 0,
        data_output_offset_bytes: definition.data_output_offset_bytes || 0,
        manual_input_address_base: "",
        manual_output_address_base: "",
        signal_type: definition.signal_type,
        analog_signal_type: definition.analog_signal_type || "",
      });
      await this.api("PUT", `/api/hardware/cards/${card.id}`, {
        manufacturer: card.manufacturer,
        card_type: card.card_type,
        description: card.description,
        channel_count: card.channel_count,
        process_input_bytes: card.process_input_bytes,
        process_output_bytes: card.process_output_bytes,
        data_input_offset_bytes: card.data_input_offset_bytes,
        data_output_offset_bytes: card.data_output_offset_bytes,
        manual_input_address_base: card.manual_input_address_base,
        manual_output_address_base: card.manual_output_address_base,
        signal_type: card.signal_type,
        analog_signal_type: card.analog_signal_type,
      });
      await this.refreshHardware();
    },

    compatibleSignals(card) {
      return this.signals.filter((signal) => {
        if (signal.signal_type !== card.signal_type) return false;
        if (!signal.analog_signal_type || !card.analog_signal_type) return true;
        return signal.analog_signal_type.toLowerCase() === card.analog_signal_type.toLowerCase();
      });
    },

    assignmentFor(card, channelIndex) {
      return this.hardwareAssignments.find((item) => item.card_id === card.id && item.channel_index === channelIndex);
    },

    assignedSignalFor(card, channelIndex) {
      const assignment = this.assignmentFor(card, channelIndex);
      return assignment ? this.signals.find((signal) => signal.id === assignment.signal_id) || null : null;
    },

    signalName(signalId) {
      const signal = this.signals.find((item) => item.id === Number(signalId));
      return signal ? signal.name : "";
    },

    async assign(card, channelIndex, signalId) {
      if (!signalId) {
        const assignment = this.assignmentFor(card, channelIndex);
        if (assignment) {
          await this.api("DELETE", `/api/hardware/cards/${card.id}/assignments/${channelIndex}`);
          await this.refreshHardware();
          await this.refreshProjectSignals();
          this.view = "hardware";
        }
        return;
      }
      await this.api("POST", `/api/hardware/cards/${card.id}/assignments`, {
        channel_index: channelIndex,
        signal_id: Number(signalId),
      });
      await this.refreshHardware();
      await this.refreshProjectSignals();
      this.view = "hardware";
    },

    signalDraftKey(card, channelIndex) {
      return `${card.id}:${channelIndex}`;
    },

    draftSignalName(card, channelIndex) {
      const key = this.signalDraftKey(card, channelIndex);
      return this.createSignalDrafts[key] || this.defaultDraftSignalName(card, channelIndex);
    },

    defaultDraftSignalName(card, channelIndex) {
      const base = (card.io_name || `SLOT${card.slot}`).toUpperCase().replace(/[^A-Z0-9_]+/g, "_").replace(/^_+|_+$/g, "") || `SLOT${card.slot}`;
      return `${card.signal_type}_${base}_${String(channelIndex).padStart(2, "0")}`;
    },

    async createAndAssign(card, channelIndex) {
      const key = this.signalDraftKey(card, channelIndex);
      await this.api("POST", `/api/hardware/cards/${card.id}/assignments`, {
        channel_index: channelIndex,
        create_signal: true,
        signal_name: (this.createSignalDrafts[key] || "").trim() || this.defaultDraftSignalName(card, channelIndex),
      });
      delete this.createSignalDrafts[key];
      await this.refreshHardware();
      await this.refreshProjectSignals();
      this.view = "hardware";
    },

    channels(card) {
      return Array.from({ length: Number(card.channel_count) }, (_, index) => index);
    },

    nextSlot() {
      if (this.hardwareCards.length === 0) return 0;
      return Math.max(...this.hardwareCards.map((card) => Number(card.slot))) + 1;
    },

    async saveProjectSetting(field, value) {
      if (!this.currentProject) return;
      const oldValue = this.currentProject[field];
      this.currentProject[field] = ["input_process_start_byte", "output_process_start_byte"].includes(field)
        ? Number(value)
        : Boolean(value);
      try {
        this.currentProject = await this.api("PUT", `/api/projects/${this.currentProject.id}`, {
          [field]: this.currentProject[field],
        });
      } catch (error) {
        this.currentProject[field] = oldValue;
      }
    },

    cardColor(card) {
      if (card.signal_type === "DI") return "module-di";
      if (card.signal_type === "DO") return "module-do";
      if (card.signal_type === "AI") return "module-ai";
      if (card.signal_type === "AO") return "module-ao";
      return "";
    },
  };
}
