function plcApp() {
  return {
    projects: [],
    gvlBlocksByProject: {},
    expandedProjects: {},
    currentProject: null,
    currentGVL: null,
    signals: [],
    selectedSignalIds: [],
    modules: [],
    hardwareCards: [],
    hardwareAssignments: [],
    hardwareLibrary: [],
    selectedModule: null,
    view: "empty",
    saveStatus: "Idle",
    error: "",
    toasts: [],
    loadingKeys: [],
    blockingLoadingKeys: [],
    errorBanner: null,
    promptModal: {
      open: false,
      title: "",
      message: "",
      value: "",
      confirmLabel: "Save",
      error: "",
      validate: null,
      onConfirm: null,
      returnFocusTo: null,
    },
    confirmModal: {
      open: false,
      title: "",
      message: "",
      confirmLabel: "Confirm",
      danger: false,
      onConfirm: null,
      returnFocusTo: null,
    },
    showHistoryPanel: false,
    projectHistory: [],

    async init() {
      await this.refreshProjects();
    },

    startLoading(key, { blocking = false } = {}) {
      if (!this.loadingKeys.includes(key)) {
        this.loadingKeys.push(key);
      }
      if (blocking && !this.blockingLoadingKeys.includes(key)) {
        this.blockingLoadingKeys.push(key);
      }
    },

    endLoading(key) {
      this.loadingKeys = this.loadingKeys.filter((item) => item !== key);
      this.blockingLoadingKeys = this.blockingLoadingKeys.filter((item) => item !== key);
    },

    isLoading(key) {
      return this.loadingKeys.includes(key);
    },

    hasBlockingLoad() {
      return this.blockingLoadingKeys.length > 0;
    },

    showBanner(message, severity = "error", dismissable = true, autoHideMs = 0) {
      const id = Date.now() + Math.random();
      this.errorBanner = { id, message, severity, dismissable };
      if (autoHideMs > 0) {
        setTimeout(() => {
          if (this.errorBanner && this.errorBanner.id === id) {
            this.errorBanner = null;
          }
        }, autoHideMs);
      }
    },

    dismissBanner() {
      this.errorBanner = null;
    },

    async api(method, path, body, requestOptions = {}) {
      const loadingKey = requestOptions.loadingKey || `${method}:${path}`;
      this.saveStatus = method === "GET" ? "Loading" : "Saving";
      this.error = "";
      this.startLoading(loadingKey, { blocking: Boolean(requestOptions.blocking) });

      const fetchOptions = {
        method,
        headers: { "Accept": "application/json" },
      };
      if (body !== undefined) {
        fetchOptions.headers["Content-Type"] = "application/json";
        fetchOptions.body = JSON.stringify(body);
      }

      try {
        const response = await fetch(path, fetchOptions);
        const contentType = response.headers.get("content-type") || "";
        const text = await response.text();
        const payload = text && contentType.includes("application/json")
          ? JSON.parse(text)
          : text;

        if (!response.ok) {
          const message = payload && payload.detail ? payload.detail : "Request failed";
          this.saveStatus = "Error";
          const errorText = Array.isArray(message) ? message.map((item) => item.msg).join(", ") : message;
          this.error = errorText;
          if (!requestOptions.suppressErrorBanner) {
            this.showBanner(errorText, "error");
          }
          throw new Error(errorText);
        }

        this.saveStatus = "Saved";
        if (requestOptions.successMessage) {
          this.showToast(requestOptions.successMessage, "success");
        }
        return payload;
      } finally {
        this.endLoading(loadingKey);
      }
    },

    showToast(message, type = "error") {
      const id = Date.now() + Math.random();
      this.toasts.push({ id, message, type });
      setTimeout(() => {
        this.toasts = this.toasts.filter((t) => t.id !== id);
      }, 4000);
    },

    trapFocus(event, container) {
      if (event.key !== "Tab" || !container) return;
      const focusable = [...container.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      )].filter((element) => element.offsetParent !== null);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    },

    openPromptModal({ title, message = "", defaultValue = "", confirmLabel = "Save", validate = null, onConfirm = null }) {
      this.promptModal = {
        open: true,
        title,
        message,
        value: defaultValue,
        confirmLabel,
        error: "",
        validate,
        onConfirm,
        returnFocusTo: document.activeElement,
      };
      queueMicrotask(() => {
        const input = document.querySelector("[data-prompt-input]");
        if (input) input.focus();
      });
    },

    closePromptModal() {
      const returnFocusTo = this.promptModal.returnFocusTo;
      this.promptModal = { ...this.promptModal, open: false, error: "", onConfirm: null, validate: null };
      if (returnFocusTo && typeof returnFocusTo.focus === "function") {
        queueMicrotask(() => returnFocusTo.focus());
      }
    },

    async submitPromptModal() {
      const value = (this.promptModal.value || "").trim();
      if (this.promptModal.validate) {
        const error = this.promptModal.validate(value);
        if (error) {
          this.promptModal.error = error;
          return;
        }
      }
      const action = this.promptModal.onConfirm;
      this.closePromptModal();
      if (action) await action(value);
    },

    openConfirmModal({ title, message, confirmLabel = "Confirm", danger = false, onConfirm = null }) {
      this.confirmModal = {
        open: true,
        title,
        message,
        confirmLabel,
        danger,
        onConfirm,
        returnFocusTo: document.activeElement,
      };
    },

    closeConfirmModal() {
      const returnFocusTo = this.confirmModal.returnFocusTo;
      this.confirmModal = { ...this.confirmModal, open: false, onConfirm: null };
      if (returnFocusTo && typeof returnFocusTo.focus === "function") {
        queueMicrotask(() => returnFocusTo.focus());
      }
    },

    async submitConfirmModal() {
      const action = this.confirmModal.onConfirm;
      this.closeConfirmModal();
      if (action) await action();
    },

    async refreshProjects() {
      this.projects = await this.api("GET", "/api/projects");
      for (const project of this.projects) {
        if (this.expandedProjects[project.id]) {
          await this.loadProjectBlocks(project.id);
        }
      }
      if (this.projects.length === 0) {
        this.view = "empty";
      }
    },

    async loadProject(id) {
      const project = await this.api("GET", `/api/projects/${id}`);
      this.currentProject = project;
      this.gvlBlocksByProject[id] = project.gvl_blocks || [];
      this.expandedProjects[id] = true;
      return project;
    },

    async loadProjectBlocks(projectId) {
      const project = await this.loadProject(projectId);
      return project.gvl_blocks || [];
    },

    async selectProject(project) {
      await this.loadProject(project.id);
      await this.loadAllSignals();
    },

    async loadAllSignals() {
      if (!this.currentProject) return;
      this.currentGVL = null;
      this.signals = await this.api("GET", `/api/gvl/projects/${this.currentProject.id}/signals`);
      await this.loadProjectHardwareContext();
      await this.normalizeSignalDataTypes();
      this.selectedSignalIds = [];
      this.view = "signals";
    },

    async refreshProjectSignals() {
      if (!this.currentProject) return;
      this.signals = await this.api("GET", `/api/gvl/projects/${this.currentProject.id}/signals`);
      await this.normalizeSignalDataTypes();
    },

    async toggleProject(project) {
      this.expandedProjects[project.id] = !this.expandedProjects[project.id];
      if (this.expandedProjects[project.id]) {
        await this.loadProjectBlocks(project.id);
      }
    },

    isExpanded(projectId) {
      return Boolean(this.expandedProjects[projectId]);
    },

    async loadGVL(id) {
      let block = null;
      for (const blocks of Object.values(this.gvlBlocksByProject)) {
        block = blocks.find((item) => item.id === id);
        if (block) break;
      }
      this.currentGVL = block || { id, name: `GVL ${id}`, gvl_type: "" };
      this.signals = await this.api("GET", `/api/gvl/gvl/${id}/signals`);
      await this.loadProjectHardwareContext();
      await this.normalizeSignalDataTypes();
      this.selectedSignalIds = [];
      this.view = "signals";
    },

    projectGvlBlocks() {
      if (!this.currentProject) return [];
      return this.gvlBlocksByProject[this.currentProject.id] || [];
    },

    async loadProjectHardwareContext() {
      if (!this.currentProject) return;
      this.hardwareCards = await this.api("GET", `/api/hardware/projects/${this.currentProject.id}/cards`);
      this.hardwareAssignments = await this.api("GET", `/api/hardware/projects/${this.currentProject.id}/assignments`);
    },

    dataTypeOptionsForType(signalType) {
      if (signalType === "DI" || signalType === "DO") return ["BOOL"];
      if (signalType === "AI") return ["INT", "UINT", "WORD", "DINT", "REAL"];
      if (signalType === "AO") return ["REAL", "INT", "UINT", "WORD"];
      return ["BOOL", "INT", "DINT", "DWORD", "REAL", "STRING"];
    },

    async normalizeSignalDataTypes() {
      const updates = [];
      for (const signal of this.signals) {
        const options = this.dataTypeOptionsForType(signal.signal_type);
        if (!options.includes(signal.plc_data_type)) {
          signal.plc_data_type = options[0];
          updates.push(this.api("PUT", `/api/gvl/signals/${signal.id}`, { plc_data_type: signal.plc_data_type }));
        }
        if (signal.signal_type !== "DI" && signal.signal_type !== "DO" && signal.normal_state) {
          signal.normal_state = "";
          updates.push(this.api("PUT", `/api/gvl/signals/${signal.id}`, { normal_state: "" }));
        }
      }
      await Promise.all(updates);
    },

    async createProject() {
      this.openPromptModal({
        title: "New project",
        defaultValue: "",
        confirmLabel: "Create",
        validate: (value) => value ? null : "Project name required",
        onConfirm: async (name) => {
          const project = await this.api("POST", "/api/projects", { name }, { loadingKey: "project:create", successMessage: "Project created" });
          this.projects.push(project);
          this.showHistoryPanel = false;
          this.projectHistory = [];
          await this.loadProject(project.id);
        },
      });
    },

    async renameProject(project) {
      this.openPromptModal({
        title: "Rename project",
        defaultValue: project.name,
        confirmLabel: "Save",
        validate: (value) => value ? null : "Project name required",
        onConfirm: async (name) => {
          if (name === project.name) return;
          const updated = await this.api("PUT", `/api/projects/${project.id}`, { name }, { loadingKey: `project:rename:${project.id}`, successMessage: "Project renamed" });
          this.projects = this.projects.map((item) => item.id === project.id ? updated : item);
          if (this.currentProject && this.currentProject.id === project.id) {
            this.currentProject = updated;
          }
        },
      });
    },

    async deleteProject(project) {
      this.openConfirmModal({
        title: "Delete project",
        message: `Delete project "${project.name}"? This cannot be undone.`,
        confirmLabel: "Delete",
        danger: true,
        onConfirm: async () => {
          await this.api("DELETE", `/api/projects/${project.id}`, undefined, { loadingKey: `project:delete:${project.id}`, blocking: true, successMessage: "Project deleted" });
          this.projects = this.projects.filter((item) => item.id !== project.id);
          delete this.gvlBlocksByProject[project.id];
          delete this.expandedProjects[project.id];
          if (this.currentProject && this.currentProject.id === project.id) {
            this.currentProject = null;
            this.currentGVL = null;
            this.signals = [];
            this.projectHistory = [];
            this.showHistoryPanel = false;
            this.view = "empty";
          }
        },
      });
    },

    async openProjectHistory() {
      if (!this.currentProject) return;
      this.projectHistory = await this.api("GET", `/api/projects/${this.currentProject.id}/history`, undefined, {
        loadingKey: `project:history:${this.currentProject.id}`,
      });
      this.showHistoryPanel = true;
    },

    closeProjectHistory() {
      this.showHistoryPanel = false;
    },

    historyTimestamp(entry) {
      try {
        return new Date(entry.timestamp).toLocaleString();
      } catch {
        return entry.timestamp;
      }
    },

    historyEntityLabel(entry) {
      const payload = entry.after_json || entry.before_json || {};
      if (entry.entity_type === "signal") {
        return payload.name || `Signal #${entry.entity_id}`;
      }
      if (entry.entity_type === "hardware_card") {
        return payload.io_name || payload.card_type || `Card #${entry.entity_id}`;
      }
      if (entry.entity_type === "channel_assignment") {
        return `Channel ${payload.channel_index ?? "?"}`;
      }
      return `${entry.entity_type} #${entry.entity_id}`;
    },

    historyActionLabel(entry) {
      if (entry.action === "insert") return "Created";
      if (entry.action === "update") return "Updated";
      if (entry.action === "delete") return "Deleted";
      return entry.action;
    },

    historyChangedFields(entry) {
      if (!entry.before_json || !entry.after_json) return [];
      return Object.keys(entry.after_json)
        .filter((key) => JSON.stringify(entry.before_json[key]) !== JSON.stringify(entry.after_json[key]))
        .slice(0, 6);
    },

    async createGVL(project) {
      this.openPromptModal({
        title: "New GVL",
        defaultValue: "GVL_IO",
        confirmLabel: "Create",
        validate: (value) => /^[A-Za-z_][A-Za-z0-9_]*$/.test(value) ? null : "Use IEC identifier format",
        onConfirm: async (name) => {
          const block = await this.api("POST", `/api/gvl/projects/${project.id}/gvl`, {
            name,
            gvl_type: "IO",
            notes: "",
          }, { loadingKey: `gvl:create:${project.id}`, successMessage: "GVL created" });
          if (!this.gvlBlocksByProject[project.id]) {
            this.gvlBlocksByProject[project.id] = [];
          }
          this.gvlBlocksByProject[project.id].push(block);
          this.currentProject = project;
          await this.loadGVL(block.id);
        },
      });
    },

    async addSignal() {
      if (!this.currentGVL) return;
      this.openPromptModal({
        title: "New signal",
        defaultValue: "DI_NewSignal",
        confirmLabel: "Create",
        validate: (value) => /^[A-Za-z_][A-Za-z0-9_]*$/.test(value) ? null : "Use IEC identifier format",
        onConfirm: async (name) => {
          const signal = await this.api("POST", `/api/gvl/gvl/${this.currentGVL.id}/signals`, {
            name,
            plc_data_type: "BOOL",
            signal_type: "DI",
            description: "",
          }, { loadingKey: `signal:create:${this.currentGVL.id}`, successMessage: "Signal created" });
          this.signals.push(signal);
        },
      });
    },

    async deleteSignal(signal) {
      this.openConfirmModal({
        title: "Delete signal",
        message: `Delete signal "${signal.name}"?`,
        confirmLabel: "Delete",
        danger: true,
        onConfirm: async () => {
          await this.api("DELETE", `/api/gvl/signals/${signal.id}`, undefined, { loadingKey: `signal:delete:${signal.id}`, successMessage: "Signal deleted" });
          this.signals = this.signals.filter((item) => item.id !== signal.id);
        },
      });
    },

    async showModuleLibrary() {
      this.view = "modules";
      this.modules = await this.api("GET", "/api/modules");
      if (this.selectedSignalIds.length === 0) {
        this.selectedModule = null;
      }
    },

    async showHardware(project = null) {
      if (project) {
        await this.loadProject(project.id);
      }
      if (!this.currentProject) return;
      this.view = "hardware";
      this.hardwareLibrary = await this.api("GET", "/api/hardware/library");
      const blocks = this.projectGvlBlocks();
      let block = this.currentGVL || blocks[0];
      if (!block) {
        block = await this.api("POST", `/api/gvl/projects/${this.currentProject.id}/gvl`, {
          name: "GVL_IO",
          gvl_type: "IO",
          notes: "",
        });
        this.gvlBlocksByProject[this.currentProject.id] = [block];
      }
      this.currentGVL = block;
      this.hardwareCards = await this.api("GET", `/api/hardware/gvl/${block.id}/cards`);
      this.hardwareAssignments = await this.api("GET", `/api/hardware/gvl/${block.id}/assignments`);
    },

    async createModule() {
      this.openPromptModal({
        title: "New module",
        defaultValue: "FB_",
        confirmLabel: "Create",
        validate: (value) => value.startsWith("FB_") ? null : "Module name must start with FB_",
        onConfirm: async (name) => {
          const module = await this.api("POST", "/api/modules", { name }, { loadingKey: "module:create", successMessage: "Module created" });
          this.modules.push(module);
        },
      });
    },

    async loadModule(module) {
      this.selectedModule = await this.api("GET", `/api/modules/${module.id}`);
    },
  };
}
