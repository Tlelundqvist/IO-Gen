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
      signal_type: "DI",
      analog_signal_type: "",
    },
    selectedDefinition: null,
    selectedCardId: null,
    selectedPlc: "PFC200",
    plcModels: ["PFC200", "750-8212", "750-8213", "750-8202", "750-352 Coupler", "750-362 Coupler"],
    signalTypes: ["DI", "DO", "AI", "AO"],
    analogTypes: ["", "4-20mA", "0-10V", "0-20mA", "+/-10V", "PT100", "PT1000", "PT100/PT1000", "Thermocouple"],
    selectedLibraryKey: "",
    librarySearch: "",
    libraryTypeFilter: "",
    showCustomModule: false,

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
      });
      await this.refreshHardware();
      if (this.hardwareCards.length) {
        this.selectedCardId = this.hardwareCards[this.hardwareCards.length - 1].id;
      }
      this.cardForm.slot = this.nextSlot();
      this.cardForm.io_name = "";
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

    addressOffset(card) {
      let offset = 0;
      const ordered = [...this.hardwareCards].sort((a, b) => (Number(a.rack) - Number(b.rack)) || (Number(a.slot) - Number(b.slot)) || (Number(a.id) - Number(b.id)));
      for (const other of ordered) {
        if (other.id === card.id) break;
        if (other.signal_type === card.signal_type) {
          offset += this.cardWidth(other);
        }
      }
      return offset;
    },

    channelAddress(card, channelIndex) {
      if (!card) return "";
      const offset = this.addressOffset(card);
      if (card.signal_type === "DI") {
        const bit = offset * 8 + Number(channelIndex);
        return `%IX${Math.floor(bit / 8)}.${bit % 8}`;
      }
      if (card.signal_type === "DO") {
        const bit = offset * 8 + Number(channelIndex);
        return `%QX${Math.floor(bit / 8)}.${bit % 8}`;
      }
      if (card.signal_type === "AI") return `%IW${offset + Number(channelIndex)}`;
      if (card.signal_type === "AO") return `%QW${offset + Number(channelIndex)}`;
      return "";
    },

    cardAddressRange(card) {
      if (!card || Number(card.channel_count) <= 0) return "-";
      const first = this.channelAddress(card, 0);
      const last = this.channelAddress(card, Number(card.channel_count) - 1);
      return first === last ? first : `${first} - ${last}`;
    },

    async saveCardField(card, field, value) {
      const oldValue = card[field];
      card[field] = field === "rack" || field === "slot" || field === "channel_count" ? Number(value) : value;
      try {
        await this.api("PUT", `/api/hardware/cards/${card.id}`, { [field]: card[field] });
        await this.refreshHardware();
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
        signal_type: definition.signal_type,
        analog_signal_type: definition.analog_signal_type || "",
      });
      await this.api("PUT", `/api/hardware/cards/${card.id}`, {
        manufacturer: card.manufacturer,
        card_type: card.card_type,
        description: card.description,
        channel_count: card.channel_count,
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

    channels(card) {
      return Array.from({ length: Number(card.channel_count) }, (_, index) => index);
    },

    nextSlot() {
      if (this.hardwareCards.length === 0) return 0;
      return Math.max(...this.hardwareCards.map((card) => Number(card.slot))) + 1;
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
