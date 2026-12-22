(function () {
    "use strict";

    var STORAGE_KEY = "helpdesk.theme";
    var COOKIE_NAME = "helpdesk_theme";
    var VALID_MODES = { light: true, dark: true, system: true };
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

    function getCookieMode() {
        try {
            var match = document.cookie.match(/(?:^|;\s*)helpdesk_theme=(light|dark|system)(?:;|$)/);
            if (match && VALID_MODES[match[1]]) {
                return match[1];
            }
        } catch (err) {
            // Ignore cookie read errors.
        }
        return null;
    }

    function getStoredMode() {
        try {
            var value = localStorage.getItem(STORAGE_KEY);
            if (value && VALID_MODES[value]) {
                return value;
            }
        } catch (err) {
            // Ignore storage errors (private mode / disabled storage).
        }
        return getCookieMode();
    }

    function getThemeMode() {
        var currentMode = root.dataset.themeMode;
        if (currentMode && VALID_MODES[currentMode]) {
            return currentMode;
        }
        return getStoredMode() || "system";
    }

    function resolveTheme(mode) {
        if (mode === "dark" || mode === "light") {
            return mode;
        }
        return getSystemTheme();
    }

    function getTheme() {
        var current = root.dataset.theme;
        if (current === "dark" || current === "light") {
            return current;
        }
        return resolveTheme(getThemeMode());
    }

    function persistMode(mode) {
        try {
            localStorage.setItem(STORAGE_KEY, mode);
        } catch (err) {
            // Ignore storage write errors.
        }
        try {
            document.cookie = COOKIE_NAME + "=" + mode + "; path=/; max-age=31536000; SameSite=Lax";
        } catch (err) {
            // Ignore cookie write errors.
        }
    }

    function syncControls(resolvedTheme, mode) {
        var isDark = resolvedTheme === "dark";
        var lang = (root.lang || "vi").toLowerCase();
        var isEn = lang.indexOf("en") === 0;
        var label = isDark
            ? (isEn ? "Switch to light mode" : "Chuyển sang chế độ sáng")
            : (isEn ? "Switch to dark mode" : "Chuyển sang chế độ tối");
        var shortText = isDark ? (isEn ? "Light" : "Sáng") : (isEn ? "Dark" : "Tối");

        document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
            btn.setAttribute("aria-pressed", String(isDark));
            btn.setAttribute("aria-label", label);
            btn.setAttribute("title", label);
            btn.dataset.themeState = resolvedTheme;
            var labelEl = btn.querySelector("[data-theme-label]");
            if (labelEl) {
                labelEl.textContent = shortText;
            }
        });

        document.querySelectorAll("[data-theme-option]").forEach(function (optionEl) {
            var optMode = optionEl.getAttribute("data-theme-option");
            var active = optMode === mode;
            optionEl.classList.toggle("is-active", active);
            optionEl.setAttribute("aria-pressed", String(active));
        });
    }

    function applyThemeMode(mode, options) {
        var normalizedMode = VALID_MODES[mode] ? mode : "system";
        var resolved = resolveTheme(normalizedMode);
        var opts = options || {};
        var changed = root.dataset.theme !== resolved || root.dataset.themeMode !== normalizedMode;

        if (opts.animate) {
            root.classList.add("theme-transitioning");
            window.setTimeout(function () {
                root.classList.remove("theme-transitioning");
            }, 260);
        }

        root.dataset.themeMode = normalizedMode;
        root.dataset.theme = resolved;
        root.dataset.bsTheme = resolved;
        root.style.colorScheme = resolved;

        if (opts.persist) {
            persistMode(normalizedMode);
        }

        syncControls(resolved, normalizedMode);

        if (changed || opts.forceEvent) {
            document.dispatchEvent(
                new CustomEvent("helpdesk:themechange", {
                    detail: {
                        theme: resolved,
                        mode: normalizedMode,
                        isDark: resolved === "dark",
                    },
                })
            );
        }

        return resolved;
    }

    function toggleTheme() {
        var next = getTheme() === "dark" ? "light" : "dark";
        return applyThemeMode(next, { persist: true, animate: true });
    }

    window.HelpdeskTheme = {
        STORAGE_KEY: STORAGE_KEY,
        COOKIE_NAME: COOKIE_NAME,
        getTheme: getTheme,
        getMode: getThemeMode,
        isDark: function () {
            return getTheme() === "dark";
        },
        setTheme: function (mode) {
            return applyThemeMode(mode, { persist: true, animate: true });
        },
        toggleTheme: toggleTheme,
    };

    // Ensure initial DOM state is synchronized without animation.
    applyThemeMode(getThemeMode(), { persist: false });

    document.addEventListener("DOMContentLoaded", function () {
        syncControls(getTheme(), getThemeMode());

        document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                toggleTheme();
            });
        });

        document.querySelectorAll("[data-theme-option]").forEach(function (optionEl) {
            optionEl.addEventListener("click", function () {
                var mode = optionEl.getAttribute("data-theme-option");
                applyThemeMode(mode, { persist: true, animate: true });
            });
        });
    });

    // Keep open tabs synchronized when theme changes in another tab.
    window.addEventListener("storage", function (event) {
        if (event.key !== STORAGE_KEY) {
            return;
        }
        var nextMode = event.newValue && VALID_MODES[event.newValue] ? event.newValue : "system";
        applyThemeMode(nextMode, { persist: false, animate: true });
    });

    // Follow OS theme changes whenever mode is "system".
    try {
        if (window.matchMedia) {
            var media = window.matchMedia("(prefers-color-scheme: dark)");
            var onMediaChange = function () {
                if (getThemeMode() === "system") {
                    applyThemeMode("system", { persist: false, animate: true });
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
