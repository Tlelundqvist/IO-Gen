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

    async init() {
      await this.refreshProjects();
    },

    async api(method, path, body) {
      this.saveStatus = method === "GET" ? "Loading" : "Saving";
      this.error = "";

      const options = {
        method,
        headers: { "Accept": "application/json" },
      };
      if (body !== undefined) {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
      }

      const response = await fetch(path, options);
      const contentType = response.headers.get("content-type") || "";
      const text = await response.text();
      const payload = text && contentType.includes("application/json")
        ? JSON.parse(text)
        : text;

      if (!response.ok) {
        const message = payload && payload.detail ? payload.detail : "Request failed";
        this.saveStatus = "Error";
        const text = Array.isArray(message) ? message.map((item) => item.msg).join(", ") : message;
        this.error = text;
        this.showToast(text, "error");
        throw new Error(text);
      }

      this.saveStatus = "Saved";
      return payload;
    },

    showToast(message, type = "error") {
      const id = Date.now() + Math.random();
      this.toasts.push({ id, message, type });
      setTimeout(() => {
        this.toasts = this.toasts.filter((t) => t.id !== id);
      }, 4000);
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
      const name = prompt("Project name");
      if (!name) return;
      const project = await this.api("POST", "/api/projects", { name });
      this.projects.push(project);
      await this.loadProject(project.id);
    },

    async renameProject(project) {
      const name = prompt("Project name", project.name);
      if (!name || name === project.name) return;
      const updated = await this.api("PUT", `/api/projects/${project.id}`, { name });
      this.projects = this.projects.map((item) => item.id === project.id ? updated : item);
      if (this.currentProject && this.currentProject.id === project.id) {
        this.currentProject = updated;
      }
    },

    async deleteProject(project) {
      if (!confirm(`Delete project "${project.name}"?`)) return;
      await this.api("DELETE", `/api/projects/${project.id}`);
      this.projects = this.projects.filter((item) => item.id !== project.id);
      delete this.gvlBlocksByProject[project.id];
      delete this.expandedProjects[project.id];
      if (this.currentProject && this.currentProject.id === project.id) {
        this.currentProject = null;
        this.currentGVL = null;
        this.signals = [];
        this.view = "empty";
      }
    },

    async createGVL(project) {
      const name = prompt("GVL name", "GVL_IO");
      if (!name) return;
      const block = await this.api("POST", `/api/gvl/projects/${project.id}/gvl`, {
        name,
        gvl_type: "IO",
        notes: "",
      });
      if (!this.gvlBlocksByProject[project.id]) {
        this.gvlBlocksByProject[project.id] = [];
      }
      this.gvlBlocksByProject[project.id].push(block);
      this.currentProject = project;
      await this.loadGVL(block.id);
    },

    async addSignal() {
      if (!this.currentGVL) return;
      const name = prompt("Signal name");
      if (!name) return;
      const signal = await this.api("POST", `/api/gvl/gvl/${this.currentGVL.id}/signals`, {
        name,
        plc_data_type: "BOOL",
        signal_type: "DI",
        description: "",
      });
      this.signals.push(signal);
    },

    async deleteSignal(signal) {
      if (!confirm(`Delete signal "${signal.name}"?`)) return;
      await this.api("DELETE", `/api/gvl/signals/${signal.id}`);
      this.signals = this.signals.filter((item) => item.id !== signal.id);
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
      const name = prompt("Module name", "FB_");
      if (!name) return;
      const module = await this.api("POST", "/api/modules", { name });
      this.modules.push(module);
    },

    async loadModule(module) {
      this.selectedModule = await this.api("GET", `/api/modules/${module.id}`);
    },
  };
}
