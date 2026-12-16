// Shared UI helpers for Daily Brew – Smart Operations Platform

document.addEventListener('DOMContentLoaded', () => {
    const sidebar = document.getElementById('appSidebar');
    const backdrop = document.getElementById('sidebarBackdrop');
    const toggleBtn = document.getElementById('sidebarToggleBtn');
    const closeBtn = document.getElementById('sidebarCloseBtn');

    if (!sidebar || !backdrop) {
        return;
    }

    const openSidebar = () => {
        sidebar.classList.add('show');
        backdrop.classList.add('show');
    };

    const closeSidebar = () => {
        sidebar.classList.remove('show');
        backdrop.classList.remove('show');
    };

    if (toggleBtn) {
        toggleBtn.addEventListener('click', openSidebar);
    }

    if (closeBtn) {
        closeBtn.addEventListener('click', closeSidebar);
    }

    backdrop.addEventListener('click', closeSidebar);
});
