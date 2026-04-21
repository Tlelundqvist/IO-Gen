function topBar() {
  return {
    topTitle() {
      if (this.currentGVL) return this.currentGVL.name;
      if (this.currentProject) return this.currentProject.name;
      return "PLC Tool";
    },

    topSubtitle() {
      if (this.currentGVL) return this.currentGVL.gvl_type || "GVL block";
      if (this.currentProject) return "Project";
      return "Open a project from the sidebar";
    },
  };
}
