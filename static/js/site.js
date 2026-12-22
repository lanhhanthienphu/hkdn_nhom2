// Dong menu sau khi chon mot muc tren dien thoai va ho tro thu gon sidebar tren desktop.
document.addEventListener("DOMContentLoaded", () => {
    const STORAGE_KEY = "helpdesk.sidebar.collapsed";
    const toggleBtn = document.querySelector("[data-sidebar-toggle]");

    const _ = window.gettext || ((s) => s);
    const applyCollapsed = (collapsed) => {
        document.body.classList.toggle("sidebar-collapsed", collapsed);
        if (toggleBtn) {
            toggleBtn.setAttribute("aria-pressed", collapsed ? "true" : "false");
            toggleBtn.title = collapsed ? _("Mở rộng thanh bên") : _("Thu gọn thanh bên");
        }
    };

    try {
        if (window.localStorage.getItem(STORAGE_KEY) === "1") {
            applyCollapsed(true);
        }
    } catch (_) {
        // Ignore storage errors in private mode.
    }

    if (toggleBtn) {
        toggleBtn.addEventListener("click", () => {
            const next = !document.body.classList.contains("sidebar-collapsed");
            applyCollapsed(next);
            try {
                window.localStorage.setItem(STORAGE_KEY, next ? "1" : "0");
            } catch (_) {
                // Ignore storage errors.
            }
        });
    }

    const sidebar = document.getElementById("sidebar");
    if (!sidebar || !window.bootstrap) return;

    sidebar.querySelectorAll("a").forEach((link) => {
        link.addEventListener("click", (event) => {
            if (!window.matchMedia("(max-width: 991.98px)").matches) return;

            const menu = window.bootstrap.Offcanvas.getInstance(sidebar);
            if (!menu || !sidebar.classList.contains("show")) return;

            const destination = new URL(link.href);
            const target = destination.pathname === window.location.pathname
                ? document.getElementById(destination.hash.slice(1))
                : null;

            if (target) {
                event.preventDefault();
                sidebar.addEventListener("hidden.bs.offcanvas", () => {
                    window.history.pushState(null, "", destination.href);
                    target.setAttribute("tabindex", "-1");
                    target.focus({ preventScroll: true });
                    target.scrollIntoView();
                }, { once: true });
            }
            menu.hide();
        });
    });
});
