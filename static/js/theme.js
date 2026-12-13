(function () {
    "use strict";

    var STORAGE_KEY = "helpdesk.theme";
    var root = document.documentElement;

    function getSystemTheme() {
        try {
            if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
                return "dark";
            }
        } catch (err) {
            // Ignore matchMedia errors in restricted browsers.
        }
        return "light";
    }

    function getStoredTheme() {
        try {
            var value = localStorage.getItem(STORAGE_KEY);
            if (value === "dark" || value === "light") {
                return value;
            }
        } catch (err) {
            // Ignore storage errors (private mode / disabled storage).
        }
        return null;
    }

    function getTheme() {
        var current = root.dataset.theme;
        if (current === "dark" || current === "light") {
            return current;
        }
        return getStoredTheme() || getSystemTheme();
    }

    function syncToggleButtons(theme) {
        var isDark = theme === "dark";
        var label = isDark ? "Chuyển sang chế độ sáng" : "Chuyển sang chế độ tối";
        var shortText = isDark ? "Sáng" : "Tối";

        document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
            btn.setAttribute("aria-pressed", String(isDark));
            btn.setAttribute("aria-label", label);
            btn.setAttribute("title", label);
            btn.dataset.themeState = theme;
            var labelEl = btn.querySelector("[data-theme-label]");
            if (labelEl) {
                labelEl.textContent = shortText;
            }
        });
    }

    function applyTheme(theme, options) {
        var normalized = theme === "dark" ? "dark" : "light";
        var opts = options || {};
        var changed = root.dataset.theme !== normalized;

        root.dataset.theme = normalized;
        root.dataset.bsTheme = normalized;
        root.style.colorScheme = normalized;

        if (opts.persist) {
            try {
                localStorage.setItem(STORAGE_KEY, normalized);
            } catch (err) {
                // Ignore storage write errors.
            }
        }

        syncToggleButtons(normalized);

        if (changed || opts.forceEvent) {
            document.dispatchEvent(
                new CustomEvent("helpdesk:themechange", {
                    detail: { theme: normalized, isDark: normalized === "dark" },
                })
            );
        }

        return normalized;
    }

    function toggleTheme() {
        var next = getTheme() === "dark" ? "light" : "dark";
        return applyTheme(next, { persist: true });
    }

    window.HelpdeskTheme = {
        STORAGE_KEY: STORAGE_KEY,
        getTheme: getTheme,
        isDark: function () {
            return getTheme() === "dark";
        },
        setTheme: function (theme) {
            return applyTheme(theme, { persist: true });
        },
        toggleTheme: toggleTheme,
    };

    // Ensure initial DOM state is synchronized.
    applyTheme(getTheme(), { persist: false });

    document.addEventListener("DOMContentLoaded", function () {
        syncToggleButtons(getTheme());

        document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                toggleTheme();
            });
        });
    });

    // Keep open tabs synchronized when theme changes in another tab.
    window.addEventListener("storage", function (event) {
        if (event.key !== STORAGE_KEY) {
            return;
        }
        var next = event.newValue === "dark" || event.newValue === "light" ? event.newValue : getSystemTheme();
        applyTheme(next, { persist: false });
    });

    // Follow OS theme changes only when the user has not explicitly picked a theme.
    try {
        if (window.matchMedia) {
            var media = window.matchMedia("(prefers-color-scheme: dark)");
            var onMediaChange = function (event) {
                if (getStoredTheme() === null) {
                    applyTheme(event.matches ? "dark" : "light", { persist: false });
                }
            };
            if (typeof media.addEventListener === "function") {
                media.addEventListener("change", onMediaChange);
            } else if (typeof media.addListener === "function") {
                media.addListener(onMediaChange);
            }
        }
    } catch (err) {
        // Ignore matchMedia listener errors.
    }
})();
