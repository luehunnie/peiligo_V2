const shell = document.querySelector("[data-sidebar-user]");
const toggle = shell.querySelector(".plg-sidebar-toggle");
const sidebarKey = `peiligo:workbench:sidebar:${shell.dataset.sidebarUser}`;

function setSidebarCollapsed(collapsed) {
    shell.classList.toggle("plg-shell--collapsed", collapsed);
    const label = collapsed ? "展开侧栏" : "折叠侧栏";
    toggle.setAttribute("aria-expanded", String(!collapsed));
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
}

setSidebarCollapsed(localStorage.getItem(sidebarKey) === "collapsed");
toggle.addEventListener("click", () => {
    const collapsed = toggle.getAttribute("aria-expanded") === "true";
    setSidebarCollapsed(collapsed);
    localStorage.setItem(sidebarKey, collapsed ? "collapsed" : "expanded");
});
