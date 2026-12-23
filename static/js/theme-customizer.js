(function () {
    "use strict";

    var STORAGE_SEASON = "helpdesk.season";
    var STORAGE_THEME = "helpdesk.theme";
    var STORAGE_MOTION = "helpdesk.motion";

    var COOKIE_SEASON = "helpdesk_season";
    var COOKIE_THEME = "helpdesk_theme";
    var COOKIE_MOTION = "helpdesk_motion";

    var VALID_SEASONS = { spring: true, summer: true, autumn: true, winter: true, classic: true, usagi: true };
    var VALID_MODES = { light: true, dark: true, system: true };
    var VALID_MOTIONS = { on: true, off: true };

    var DEFAULTS = {
        season: "summer",
        mode: "light",
        motion: "on",
    };

    var root = document.documentElement;

    function getCookie(name) {
        try {
            var escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
            var match = document.cookie.match(new RegExp("(?:^|;\\s*)" + escaped + "=([^;]+)"));
            return match ? decodeURIComponent(match[1]) : null;
        } catch (e) {
            return null;
        }
    }

    function setCookie(name, value) {
        try {
            document.cookie = name + "=" + encodeURIComponent(value) + "; path=/; max-age=31536000; SameSite=Lax";
        } catch (e) {
            // Ignore cookie write errors.
        }
    }

    function getStorage(key) {
        try {
            return localStorage.getItem(key);
        } catch (e) {
            return null;
        }
    }

    function setStorage(key, value) {
        try {
            localStorage.setItem(key, value);
        } catch (e) {
            // Ignore storage write errors.
        }
    }

    function getSystemTheme() {
        try {
            if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
                return "dark";
            }
        } catch (e) {
            // Ignore matchMedia errors.
        }
        return "light";
    }

    function prefersReducedMotion() {
        try {
            return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
        } catch (e) {
            return false;
        }
    }

    function readPref(storageKey, cookieName, validMap, fallback) {
        var val = getStorage(storageKey);
        if (val && validMap[val]) return val;
        val = getCookie(cookieName);
        if (val && validMap[val]) return val;
        return fallback;
    }

    function resolveTheme(mode) {
        if (mode === "dark" || mode === "light") return mode;
        return getSystemTheme();
    }

    /* ======================================================================
       SINGLE-CONTROLLER HTML5 CANVAS PARTICLE ENGINE
       Manages Sidebar, Auth (Login/Register), and Preview canvases cleanly
       with a single requestAnimationFrame loop and strict lifecycle cleanup.
       ====================================================================== */
    var SEASON_PALETTES = {
        spring: ["#F9A8D4", "#FBCFE8", "#FFE4E6", "#99F6E4"],
        summer: ["#F8B828", "#38BDF8", "#FFFFFF", "#7DD3FC"],
        autumn: ["#F59E0B", "#D97706", "#EA580C", "#B45309", "#0F6B73"],
        winter: ["#FFFFFF", "#BAE6FD", "#CBD5E1", "#7DD3FC"],
        usagi: ["#EC4899", "#F59E0B", "#FB923C", "#F472B6", "#FBBF24", "#FFE066"],
    };

    var ParticleController = (function () {
        var slots = {}; // role -> { canvas, ctx, season, motion, particles, width, height, count }
        var rafId = null;
        var lastTime = 0;

        function createParticle(season, w, h, randomY) {
            var palette = SEASON_PALETTES[season] || SEASON_PALETTES.summer;
            var color = palette[Math.floor(Math.random() * palette.length)];
            if (season === "usagi") {
                var roll = Math.random();
                var kind = roll < 0.34 ? "heart" : roll < 0.74 ? "sparkle" : "orb";
                var floatUp = kind === "heart";
                return {
                    kind: kind,
                    x: Math.random() * Math.max(w, 120),
                    y: randomY ? Math.random() * Math.max(h, 120) : floatUp ? h + 16 : -16 - Math.random() * 30,
                    size: kind === "orb" ? 3.2 + Math.random() * 3.0 : 6.5 + Math.random() * 5.3,
                    speedY: floatUp ? -(20 + Math.random() * 22) : 16 + Math.random() * 22,
                    driftAmp: 14 + Math.random() * 22,
                    driftFreq: 0.9 + Math.random() * 1.2,
                    phase: Math.random() * Math.PI * 2,
                    angle: (Math.random() - 0.5) * 0.5,
                    spin: (Math.random() - 0.5) * 1.8,
                    alpha: 0.68 + Math.random() * 0.28,
                    color: color,
                };
            }
            var sizeBase = season === "summer" ? 2.2 : season === "winter" ? 2.8 : 5.5;
            return {
                x: Math.random() * Math.max(w, 120),
                y: randomY ? Math.random() * Math.max(h, 120) : -16 - Math.random() * 40,
                size: sizeBase + Math.random() * (season === "summer" ? 2.6 : 5.5),
                speedY: (season === "winter" ? 18 : season === "summer" ? 14 : 24) + Math.random() * 24,
                driftAmp: 12 + Math.random() * 22,
                driftFreq: 0.6 + Math.random() * 1.1,
                phase: Math.random() * Math.PI * 2,
                angle: Math.random() * Math.PI * 2,
                spin: (Math.random() - 0.5) * 1.5,
                alpha: 0.42 + Math.random() * 0.45,
                color: color,
            };
        }

        function resizeSlot(slot) {
            var canvas = slot.canvas;
            var rect = canvas.getBoundingClientRect();
            var w = Math.max(1, Math.floor(rect.width || canvas.clientWidth || 0));
            var h = Math.max(1, Math.floor(rect.height || canvas.clientHeight || 0));
            var dpr = Math.min(window.devicePixelRatio || 1, 2);
            if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
                canvas.width = Math.floor(w * dpr);
                canvas.height = Math.floor(h * dpr);
            }
            slot.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            slot.width = w;
            slot.height = h;
        }

        function populateSlot(slot) {
            slot.particles = [];
            if (slot.season === "classic" || slot.motion !== "on" || prefersReducedMotion()) {
                return;
            }
            resizeSlot(slot);
            var area = slot.width * slot.height;
            var count = slot.role === "auth"
                ? Math.min(44, Math.max(18, Math.floor(area / 28000)))
                : slot.role === "preview"
                    ? 14
                    : Math.min(20, Math.max(10, Math.floor(area / 14000)));
            if (slot.season === "usagi") {
                count = Math.min(slot.role === "auth" ? 56 : 34, Math.round(count * 1.6));
            }
            for (var i = 0; i < count; i++) {
                slot.particles.push(createParticle(slot.season, slot.width, slot.height, true));
            }
        }

        function drawParticle(ctx, season, p, t) {
            ctx.save();
            ctx.translate(p.x, p.y);
            ctx.globalAlpha = p.alpha;

            if (season === "spring") {
                ctx.rotate(p.angle);
                ctx.fillStyle = p.color;
                ctx.beginPath();
                ctx.moveTo(0, -p.size * 0.6);
                ctx.bezierCurveTo(p.size * 0.75, -p.size * 0.45, p.size * 0.65, p.size * 0.55, 0, p.size * 0.7);
                ctx.bezierCurveTo(-p.size * 0.65, p.size * 0.55, -p.size * 0.75, -p.size * 0.45, 0, -p.size * 0.6);
                ctx.fill();
            } else if (season === "summer") {
                var twinkle = 0.55 + 0.45 * Math.sin(t * 2.4 + p.phase);
                ctx.globalAlpha = p.alpha * twinkle;
                ctx.shadowColor = p.color;
                ctx.shadowBlur = 10;
                ctx.fillStyle = p.color;
                ctx.beginPath();
                ctx.arc(0, 0, p.size, 0, Math.PI * 2);
                ctx.fill();
            } else if (season === "autumn") {
                ctx.rotate(p.angle);
                ctx.fillStyle = p.color;
                ctx.beginPath();
                ctx.moveTo(0, -p.size * 0.85);
                ctx.quadraticCurveTo(p.size * 0.8, -p.size * 0.1, 0, p.size * 0.85);
                ctx.quadraticCurveTo(-p.size * 0.8, -p.size * 0.1, 0, -p.size * 0.85);
                ctx.fill();
            } else if (season === "winter") {
                var fadeRatio = Math.max(0.15, 1 - (p.y / Math.max(1, ctx.canvas.clientHeight || 600)) * 0.35);
                ctx.globalAlpha = p.alpha * fadeRatio;
                ctx.shadowColor = "#BAE6FD";
                ctx.shadowBlur = 7;
                ctx.fillStyle = p.color;
                ctx.beginPath();
                ctx.arc(0, 0, p.size, 0, Math.PI * 2);
                ctx.fill();
            } else if (season === "usagi") {
                var pulse = 0.72 + 0.28 * Math.sin(t * 3.6 + p.phase);
                var scale = 0.88 + 0.20 * Math.sin(t * 3.2 + p.phase);
                ctx.globalAlpha = p.alpha * pulse;
                ctx.scale(scale, scale);
                ctx.fillStyle = p.color;
                if (p.kind === "heart") {
                    ctx.rotate(p.angle * 0.4);
                    ctx.shadowColor = p.color;
                    ctx.shadowBlur = 10;
                    ctx.strokeStyle = "rgba(255, 255, 255, 0.85)";
                    ctx.lineWidth = 0.8;
                    var hs = p.size * 0.72;
                    ctx.beginPath();
                    ctx.moveTo(0, hs * 0.4);
                    ctx.bezierCurveTo(hs * 0.8, -hs * 0.5, hs * 1.4, hs * 0.5, 0, hs * 1.35);
                    ctx.bezierCurveTo(-hs * 1.4, hs * 0.5, -hs * 0.8, -hs * 0.5, 0, hs * 0.4);
                    ctx.fill();
                    ctx.stroke();
                } else if (p.kind === "sparkle") {
                    ctx.rotate(p.angle);
                    ctx.shadowColor = p.color;
                    ctx.shadowBlur = 12;
                    ctx.strokeStyle = "rgba(255, 255, 255, 0.9)";
                    ctx.lineWidth = 0.8;
                    var sp = p.size * 1.15;
                    ctx.beginPath();
                    ctx.moveTo(0, -sp);
                    ctx.quadraticCurveTo(0, 0, sp, 0);
                    ctx.quadraticCurveTo(0, 0, 0, sp);
                    ctx.quadraticCurveTo(0, 0, -sp, 0);
                    ctx.quadraticCurveTo(0, 0, 0, -sp);
                    ctx.fill();
                    ctx.stroke();
                } else {
                    ctx.shadowColor = p.color;
                    ctx.shadowBlur = 12;
                    ctx.beginPath();
                    ctx.arc(0, 0, p.size, 0, Math.PI * 2);
                    ctx.fill();
                }
            }

            ctx.restore();
        }

        function hasAnyActiveSlot() {
            if (document.hidden || prefersReducedMotion()) return false;
            var keys = Object.keys(slots);
            for (var i = 0; i < keys.length; i++) {
                var s = slots[keys[i]];
                if (s && s.season !== "classic" && s.motion === "on" && s.particles.length > 0) {
                    return true;
                }
            }
            return false;
        }

        function stopLoop() {
            if (rafId !== null) {
                window.cancelAnimationFrame(rafId);
                rafId = null;
            }
            lastTime = 0;
        }

        function tick(now) {
            if (!hasAnyActiveSlot()) {
                stopLoop();
                return;
            }
            if (!lastTime) lastTime = now;
            var dt = Math.min(0.05, (now - lastTime) / 1000);
            lastTime = now;
            var t = now / 1000;

            var keys = Object.keys(slots);
            for (var i = 0; i < keys.length; i++) {
                var slot = slots[keys[i]];
                if (!slot) continue;
                slot.ctx.clearRect(0, 0, slot.width, slot.height);
                if (slot.season === "classic" || slot.motion !== "on") {
                    continue;
                }
                for (var j = 0; j < slot.particles.length; j++) {
                    var p = slot.particles[j];
                    p.y += p.speedY * dt;
                    p.x += Math.sin(t * p.driftFreq + p.phase) * p.driftAmp * dt;
                    p.angle += p.spin * dt;
                    if ((p.speedY >= 0 && p.y > slot.height + 16) || (p.speedY < 0 && p.y < -20)) {
                        slot.particles[j] = createParticle(slot.season, slot.width, slot.height, false);
                    }
                    drawParticle(slot.ctx, slot.season, p, t);
                }
            }

            rafId = window.requestAnimationFrame(tick);
        }

        function ensureLoop() {
            if (hasAnyActiveSlot()) {
                if (rafId === null) {
                    lastTime = 0;
                    rafId = window.requestAnimationFrame(tick);
                }
            } else {
                stopLoop();
            }
        }

        return {
            setSlot: function (role, canvas, season, motion) {
                if (!canvas || !canvas.getContext) return;
                var ctx = canvas.getContext("2d");
                if (!ctx) return;
                var slot = slots[role];
                if (!slot || slot.canvas !== canvas) {
                    slot = { role: role, canvas: canvas, ctx: ctx, season: season, motion: motion, particles: [], width: 0, height: 0 };
                    slots[role] = slot;
                } else {
                    slot.season = season;
                    slot.motion = motion;
                }
                // Always clear old season immediately before initializing the new one
                resizeSlot(slot);
                slot.ctx.clearRect(0, 0, slot.width, slot.height);
                populateSlot(slot);
                ensureLoop();
            },
            handleResize: function () {
                Object.keys(slots).forEach(function (role) {
                    var s = slots[role];
                    if (s) {
                        resizeSlot(s);
                        if (s.season === "classic" || s.motion !== "on") {
                            s.ctx.clearRect(0, 0, s.width, s.height);
                        }
                    }
                });
            },
            handleVisibility: function () {
                if (document.hidden) {
                    stopLoop();
                } else {
                    ensureLoop();
                }
            },
        };
    })();

    function applyGlobalAppearance(prefs, options) {
        var season = VALID_SEASONS[prefs.season] ? prefs.season : DEFAULTS.season;
        var mode = VALID_MODES[prefs.mode] ? prefs.mode : DEFAULTS.mode;
        var motion = VALID_MOTIONS[prefs.motion] ? prefs.motion : DEFAULTS.motion;
        var resolved = resolveTheme(mode);
        var opts = options || {};

        if (opts.animate) {
            root.classList.add("theme-transitioning");
            window.setTimeout(function () {
                root.classList.remove("theme-transitioning");
            }, 260);
        }

        root.dataset.season = season;
        root.dataset.themeMode = mode;
        root.dataset.theme = resolved;
        root.dataset.bsTheme = resolved;
        root.dataset.motion = motion;
        root.style.colorScheme = resolved;

        if (opts.persist) {
            setStorage(STORAGE_SEASON, season);
            setStorage(STORAGE_THEME, mode);
            setStorage(STORAGE_MOTION, motion);
            setCookie(COOKIE_SEASON, season);
            setCookie(COOKIE_THEME, mode);
            setCookie(COOKIE_MOTION, motion);
        }

        var sidebarCanvas = document.querySelector('[data-season-canvas="sidebar"]');
        if (sidebarCanvas) {
            ParticleController.setSlot("sidebar", sidebarCanvas, season, motion);
        }
        var heroCanvas = document.querySelector('[data-season-canvas="hero"]');
        if (heroCanvas) {
            ParticleController.setSlot("hero", heroCanvas, season, motion);
        }
        var authCanvas = document.querySelector('[data-season-canvas="auth"]');
        if (authCanvas) {
            ParticleController.setSlot("auth", authCanvas, season, motion);
        }

        document.dispatchEvent(
            new CustomEvent("helpdesk:themechange", {
                detail: {
                    season: season,
                    mode: mode,
                    theme: resolved,
                    motion: motion,
                    isDark: resolved === "dark",
                },
            })
        );
    }

    function initAppearanceSettingsPage() {
        var page = document.querySelector("[data-appearance-settings]");
        if (!page) return;

        var seasonCards = page.querySelectorAll("[data-select-season]");
        var quickApplyBtns = page.querySelectorAll("[data-quick-apply-season]");
        var modeButtons = page.querySelectorAll("[data-select-mode]");
        var motionToggle = page.querySelector("[data-select-motion]");
        var applyBtn = page.querySelector("[data-appearance-apply]");
        var resetBtn = page.querySelector("[data-appearance-reset]");
        var feedbackEl = page.querySelector("[data-appearance-feedback]");

        var inputSeason = page.querySelector('input[name="season"]');
        var inputTheme = page.querySelector('input[name="theme"]');
        var inputMotion = page.querySelector('input[name="motion"]');

        var draft = {
            season: readPref(STORAGE_SEASON, COOKIE_SEASON, VALID_SEASONS, DEFAULTS.season),
            mode: readPref(STORAGE_THEME, COOKIE_THEME, VALID_MODES, DEFAULTS.mode),
            motion: readPref(STORAGE_MOTION, COOKIE_MOTION, VALID_MOTIONS, DEFAULTS.motion),
        };

        function showFeedback(text) {
            if (!feedbackEl) return;
            feedbackEl.textContent = text;
            feedbackEl.hidden = false;
        }

        function syncSettingsUI() {
            var appliedSeason = root.dataset.season || DEFAULTS.season;
            seasonCards.forEach(function (card) {
                var cardSeason = card.getAttribute("data-select-season");
                var selected = cardSeason === draft.season;
                var isApplied = cardSeason === appliedSeason;
                card.classList.toggle("is-selected", selected);
                card.classList.toggle("is-applied", isApplied);
                card.setAttribute("aria-pressed", String(selected));
                var badge = card.querySelector("[data-active-badge]");
                if (badge) {
                    badge.hidden = !isApplied;
                }
            });

            modeButtons.forEach(function (btn) {
                var active = btn.getAttribute("data-select-mode") === draft.mode;
                btn.classList.toggle("is-active", active);
                btn.setAttribute("aria-pressed", String(active));
            });

            if (motionToggle) {
                motionToggle.checked = draft.motion === "on";
            }

            if (inputSeason) inputSeason.value = draft.season;
            if (inputTheme) inputTheme.value = draft.mode;
            if (inputMotion) inputMotion.value = draft.motion;
        }

        function commitAppearance(messageKey, triggerBtn) {
            if (triggerBtn) {
                triggerBtn.disabled = true;
            }
            applyGlobalAppearance(draft, { persist: true, animate: true });
            syncSettingsUI();
            var _ = window.gettext || function (s) { return s; };
            showFeedback(_(messageKey));
            window.setTimeout(function () {
                if (triggerBtn) {
                    triggerBtn.disabled = false;
                }
            }, 180);
        }

        seasonCards.forEach(function (card) {
            card.addEventListener("click", function () {
                draft.season = card.getAttribute("data-select-season");
                syncSettingsUI();
            });
            card.addEventListener("keydown", function (event) {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    draft.season = card.getAttribute("data-select-season");
                    syncSettingsUI();
                }
            });
        });

        quickApplyBtns.forEach(function (btn) {
            btn.addEventListener("click", function (event) {
                event.stopPropagation();
                draft.season = btn.getAttribute("data-quick-apply-season");
                commitAppearance("Đã áp dụng giao diện mới cho toàn hệ thống.", btn);
            });
        });

        modeButtons.forEach(function (btn) {
            btn.addEventListener("click", function () {
                draft.mode = btn.getAttribute("data-select-mode");
                commitAppearance("Đã áp dụng giao diện mới cho toàn hệ thống.");
            });
        });

        if (motionToggle) {
            motionToggle.addEventListener("change", function () {
                draft.motion = motionToggle.checked ? "on" : "off";
                commitAppearance("Đã áp dụng giao diện mới cho toàn hệ thống.");
            });
        }

        if (applyBtn) {
            applyBtn.addEventListener("click", function () {
                commitAppearance("Đã áp dụng giao diện mới cho toàn hệ thống.", applyBtn);
            });
        }

        if (resetBtn) {
            resetBtn.addEventListener("click", function () {
                draft = {
                    season: DEFAULTS.season,
                    mode: DEFAULTS.mode,
                    motion: DEFAULTS.motion,
                };
                commitAppearance("Đã khôi phục giao diện mặc định.", resetBtn);
            });
        }

        syncSettingsUI();
    }

    var initial = {
        season: readPref(STORAGE_SEASON, COOKIE_SEASON, VALID_SEASONS, DEFAULTS.season),
        mode: readPref(STORAGE_THEME, COOKIE_THEME, VALID_MODES, DEFAULTS.mode),
        motion: readPref(STORAGE_MOTION, COOKIE_MOTION, VALID_MOTIONS, DEFAULTS.motion),
    };
    applyGlobalAppearance(initial, { persist: false });

    function preloadSeasonalImages() {
        try {
            var style = window.getComputedStyle(root);
            ["--bg-spring", "--bg-summer", "--bg-autumn", "--bg-winter", "--bg-usagi"].forEach(function (prop) {
                var val = style.getPropertyValue(prop);
                var match = val && val.match(/url\(["']?([^"')]+)["']?\)/);
                if (match && match[1]) {
                    var img = new Image();
                    img.src = match[1];
                }
            });
        } catch (e) {
            // Ignore preload errors.
        }
    }

    document.addEventListener("DOMContentLoaded", function () {
        applyGlobalAppearance(initial, { persist: false });
        initAppearanceSettingsPage();
        preloadSeasonalImages();
    });

    document.addEventListener("visibilitychange", ParticleController.handleVisibility);
    window.addEventListener("resize", ParticleController.handleResize);

    // Sync theme changes across open tabs
    window.addEventListener("storage", function (event) {
        if (
            event.key === STORAGE_SEASON ||
            event.key === STORAGE_THEME ||
            event.key === STORAGE_MOTION
        ) {
            applyGlobalAppearance(
                {
                    season: readPref(STORAGE_SEASON, COOKIE_SEASON, VALID_SEASONS, DEFAULTS.season),
                    mode: readPref(STORAGE_THEME, COOKIE_THEME, VALID_MODES, DEFAULTS.mode),
                    motion: readPref(STORAGE_MOTION, COOKIE_MOTION, VALID_MOTIONS, DEFAULTS.motion),
                },
                { persist: false, animate: true }
            );
        }
    });

    window.HelpdeskAppearance = {
        getPreferences: function () {
            return {
                season: readPref(STORAGE_SEASON, COOKIE_SEASON, VALID_SEASONS, DEFAULTS.season),
                mode: readPref(STORAGE_THEME, COOKIE_THEME, VALID_MODES, DEFAULTS.mode),
                motion: readPref(STORAGE_MOTION, COOKIE_MOTION, VALID_MOTIONS, DEFAULTS.motion),
            };
        },
        apply: function (prefs) {
            applyGlobalAppearance(prefs, { persist: true, animate: true });
        },
        reset: function () {
            applyGlobalAppearance(DEFAULTS, { persist: true, animate: true });
        },
    };
})();
