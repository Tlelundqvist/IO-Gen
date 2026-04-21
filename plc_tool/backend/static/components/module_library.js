function moduleLibrary() {
  return {
    mode: "browse",
    search: "",
    expandedModuleId: null,
    activeModule: null,
    moduleForm: { id: null, name: "FB_", description: "", category: "" },
    templates: [],
    edit: null,
    draft: "",
    applyModule: null,
    applyPrefix: "",

    filteredModules() {
      const term = this.search.trim().toLowerCase();
      if (!term) return this.modules;
      return this.modules.filter((module) => {
        return `${module.name} ${module.category}`.toLowerCase().includes(term);
      });
    },

    async refreshModules() {
      this.modules = await this.api("GET", "/api/modules");
    },

    async toggleModule(module) {
      this.expandedModuleId = this.expandedModuleId === module.id ? null : module.id;
      if (this.expandedModuleId) {
        this.activeModule = await this.api("GET", `/api/modules/${module.id}`);
      }
    },

    openApply(module) {
      this.applyModule = module;
      this.applyPrefix = this.currentGVL ? this.currentGVL.name : module.name.replace(/^FB_/, "");
    },

    closeApply() {
      this.applyModule = null;
      this.applyPrefix = "";
    },

    async applyToGVL() {
      if (!this.currentGVL || !this.applyModule) return;
      await this.api("POST", `/api/modules/${this.applyModule.id}/instantiate`, {
        gvl_block_id: this.currentGVL.id,
        prefix: this.applyPrefix || this.applyModule.name.replace(/^FB_/, ""),
      });
      await this.loadGVL(this.currentGVL.id);
      await this.refreshModules();
      this.closeApply();
    },

    newModule() {
      this.mode = "edit";
      this.activeModule = null;
      this.moduleForm = { id: null, name: "FB_", description: "", category: "" };
      this.templates = [];
    },

    async editModule(module) {
      const detail = await this.api("GET", `/api/modules/${module.id}`);
      this.mode = "edit";
      this.activeModule = detail;
      this.moduleForm = {
        id: detail.id,
        name: detail.name,
        description: detail.description,
        category: detail.category,
      };
      this.templates = detail.signal_templates || [];
    },

    async saveModule() {
      if (!this.moduleForm.name.startsWith("FB_")) {
        this.error = "Module name must start with FB_";
        return;
      }
      const body = {
        name: this.moduleForm.name,
        description: this.moduleForm.description,
        category: this.moduleForm.category,
      };
      if (this.moduleForm.id) {
        await this.api("PUT", `/api/modules/${this.moduleForm.id}`, body);
      } else {
        const created = await this.api("POST", "/api/modules", body);
        this.moduleForm.id = created.id;
      }
      await this.refreshModules();
    },

    async deleteModule() {
      if (!this.moduleForm.id) return;
      await this.api("DELETE", `/api/modules/${this.moduleForm.id}`);
      await this.refreshModules();
      this.mode = "browse";
      this.templates = [];
    },

    async addTemplate() {
      await this.saveModule();
      if (!this.moduleForm.id) return;
      const template = await this.api("POST", `/api/modules/${this.moduleForm.id}/signals`, {
        name_suffix: "Signal",
        plc_data_type: "BOOL",
        signal_type: "DI",
        sort_order: this.templates.length,
      });
      this.templates.push(template);
    },

    startEdit(row, field) {
      this.edit = { id: row.id, field, original: row[field] ?? "" };
      this.draft = row[field] ?? "";
      this.$nextTick(() => {
        const input = this.$root.querySelector(`[data-template-edit="${row.id}:${field}"]`);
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
        await this.api("PUT", `/api/modules/signals/${row.id}`, { [field]: newValue });
      } catch (error) {
        row[field] = oldValue;
      }
    },

    cancelEdit(row, field) {
      if (!this.edit || this.edit.id !== row.id || this.edit.field !== field) return;
      row[field] = this.edit.original;
      this.edit = null;
    },

    async saveTemplateField(row, field, value) {
      const oldValue = row[field];
      row[field] = value;
      try {
        await this.api("PUT", `/api/modules/signals/${row.id}`, { [field]: value });
      } catch (error) {
        row[field] = oldValue;
      }
    },

    async deleteTemplate(row) {
      const oldTemplates = [...this.templates];
      this.templates = this.templates.filter((template) => template.id !== row.id);
      try {
        await this.api("DELETE", `/api/modules/signals/${row.id}`);
      } catch (error) {
        this.templates = oldTemplates;
      }
    },

    async createFromSelection() {
      if (!this.currentGVL || this.selectedSignalIds.length === 0) return;
      if (!this.moduleForm.name.startsWith("FB_")) {
        this.error = "Module name must start with FB_";
        return;
      }
      const created = await this.api("POST", "/api/modules/from-gvl", {
        gvl_block_id: this.currentGVL.id,
        signal_ids: this.selectedSignalIds,
        module_name: this.moduleForm.name,
      });
      this.moduleForm = {
        id: created.id,
        name: created.name,
        description: created.description,
        category: created.category,
      };
      this.templates = created.signal_templates || [];
      await this.refreshModules();
    },
  };
}
