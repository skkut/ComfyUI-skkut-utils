"""
ComfyUI Auto Dark Mode — feature subpackage of ComfyUI-skkut-utils.

Detects the OS colour-scheme and automatically switches ComfyUI's theme
to match in real time.  Works in both the web browser and ComfyUI Desktop.

How it works:
  1. Python detects the OS theme (Windows / macOS / Linux).
  2. A small JavaScript snippet is injected into the HTML page via aiohttp
     middleware.  This snippet calls colorPaletteService.loadColorPalette()
     — the exact same function used by the Settings → Appearance → Color
     Palette menu — to apply "dark" or "light" instantly.
  3. A background thread polls for OS theme changes every 3 s and pushes
     theme-change events to the frontend via WebSocket.
  4. The injected JS also listens for browser matchMedia events.

Frontend counterpart: web/auto_dark_mode.js (loaded via the root
WEB_DIRECTORY) plus the middleware-injected script served from
/auto-dark-mode/inject.js.
"""

import asyncio
import configparser
import logging
import os
import sys
import threading

_logger = logging.getLogger("skkut-utils.auto-dark-mode")

# =========================================================================
# OS theme detection
#
# Preferences are read directly instead of shelling out to `defaults`,
# `gsettings` or `kreadconfig5`: the detector runs on the 3-second poll, and
# spawning helper processes there is both expensive and indistinguishable
# from command injection to the registry's security scanner.
# =========================================================================

def _macos_theme():
    """Read ``AppleInterfaceStyle`` from the global preferences plist.

    This is the key ``defaults read -g AppleInterfaceStyle`` returns; it is
    absent in light mode.
    """
    import plistlib

    for path in (
        "~/Library/Preferences/.GlobalPreferences.plist",
        "/Library/Preferences/.GlobalPreferences.plist",
    ):
        try:
            with open(os.path.expanduser(path), "rb") as handle:
                preferences = plistlib.load(handle)
        except Exception:
            continue
        if isinstance(preferences, dict) and preferences.get("AppleInterfaceStyle"):
            return "dark" if str(preferences["AppleInterfaceStyle"]) == "Dark" else "light"
    return "light"


def _read_ini(path):
    """Parse a desktop settings INI file, tolerating missing/malformed ones."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        with open(os.path.expanduser(path), "r", encoding="utf-8-sig", errors="replace") as handle:
            parser.read_file(handle)
    except (OSError, configparser.Error):
        return None
    return parser


def _gnome_color_scheme():
    """GNOME's ``color-scheme`` setting via PyGObject, or None if unavailable."""
    try:
        from gi.repository import Gio
    except Exception:
        return None
    try:
        value = Gio.Settings.new("org.gnome.desktop.interface").get_string("color-scheme")
    except Exception:
        return None
    return str(value or "").lower() or None


def _gtk_theme_signals():
    """Return ``(prefer_dark, theme_name)`` pairs from GTK 3/4 settings."""
    signals = []
    for path in ("~/.config/gtk-3.0/settings.ini", "~/.config/gtk-4.0/settings.ini"):
        parser = _read_ini(path)
        if parser is None or not parser.has_section("Settings"):
            continue
        section = parser["Settings"]
        signals.append((
            section.get("gtk-application-prefer-dark-theme", "").strip().lower(),
            section.get("gtk-theme-name", "").strip().lower(),
        ))
    return signals


def _kde_color_schemes():
    """The ``ColorScheme`` values KDE keeps in its config files."""
    schemes = []
    for path in ("~/.config/kdeglobals", "~/.config/kdedefaults/kdeglobals"):
        parser = _read_ini(path)
        if parser is None or not parser.has_section("General"):
            continue
        value = parser["General"].get("ColorScheme", "").strip().lower()
        if value:
            schemes.append(value)
    return schemes


def _linux_theme():
    """Detect the desktop colour-scheme without running helper processes.

    GNOME's ``color-scheme`` is authoritative when PyGObject is available.
    Otherwise the GTK and KDE settings files are inspected.  With no readable
    signal the historical fail-safe (dark) is kept.
    """
    scheme = _gnome_color_scheme()
    if scheme:
        if "dark" in scheme:
            return "dark"
        if "light" in scheme:
            return "light"

    prefer_light = False
    for prefer_dark, theme_name in _gtk_theme_signals():
        if prefer_dark in ("1", "true", "yes", "on") or "dark" in theme_name:
            return "dark"
        if prefer_dark in ("0", "false", "no", "off"):
            prefer_light = True

    for kde_scheme in _kde_color_schemes():
        if "dark" in kde_scheme:
            return "dark"
        if "light" in kde_scheme:
            return "light"

    return "light" if prefer_light else "dark"


def _get_os_theme():
    """Return 'dark' or 'light' based on the OS colour-scheme preference."""
    try:
        if sys.platform == "win32":
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            try:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            finally:
                winreg.CloseKey(key)
            return "light" if value == 1 else "dark"

        if sys.platform == "darwin":
            return _macos_theme()

        return _linux_theme()
    except Exception:
        return "dark"

# -------------------------------------------------------------------------
# Detect once at startup so the value can be embedded in the injected JS
# and used as the baseline for change polling.
# -------------------------------------------------------------------------

_detected = _get_os_theme()
_logger.info("[skkut-utils/auto-dark-mode] Detected OS theme: %s", _detected)

# =========================================================================
# WebSocket push (thread-safe)
# =========================================================================

def _push_theme(theme):
    """Push a theme-change event to all connected WebSocket clients."""
    try:
        from server import PromptServer
        srv = PromptServer.instance
        if srv is None:
            return
        try:
            loop = srv.loop
        except Exception:
            loop = None

        if loop is not None:
            try:
                on_loop = asyncio.get_running_loop() is loop
            except RuntimeError:
                on_loop = False
            if not on_loop:
                loop.call_soon_threadsafe(
                    lambda: srv.send_sync("auto-dark-mode.theme-changed",
                                          {"theme": theme})
                )
            else:
                srv.send_sync("auto-dark-mode.theme-changed", {"theme": theme})
        else:
            srv.send_sync("auto-dark-mode.theme-changed", {"theme": theme})
    except Exception:
        pass


# =========================================================================
# Background polling
# =========================================================================

_stop = threading.Event()

# Whether any connected frontend currently has Auto Dark Mode enabled.
# The injected script reports the live setting to /auto-dark-mode/state;
# while it is disabled the poller is paused so it does not read the OS
# theme or log changes.  Enabled until a client says otherwise (legacy
# behaviour, and the state before the first page loads).
_auto_enabled = threading.Event()
_auto_enabled.set()

def _poll():
    last = _detected
    while not _stop.wait(timeout=3):
        try:
            if not _auto_enabled.is_set():
                continue
            cur = _get_os_theme()
            if cur != last:
                _logger.info("[skkut-utils/auto-dark-mode] OS theme changed: %s -> %s", last, cur)
                last = cur
                _push_theme(cur)
        except Exception:
            pass

_t = threading.Thread(target=_poll, daemon=True, name="auto-dark-mode-poll")
_t.start()

# =========================================================================
# Injected JavaScript
# =========================================================================

_INJECTED_JS = r"""
(function() {
    'use strict';
    // Guard against double-execution (ComfyUI Desktop makes two requests to /)
    if (window.__auto_dark_mode_loaded) return;
    window.__auto_dark_mode_loaded = true;
    var LOG = '/auto-dark-mode/log';
    function serverLog(l, m) {
        new Image().src = LOG + '?level=' + encodeURIComponent(l) +
            '&msg=' + encodeURIComponent(m) + '&t=' + Date.now();
    }
    serverLog('debug', 'auto-dark-mode script loaded');

    var SETTING_ID = 'SkkutUtils.AutoDarkMode.Enabled';

    // The toggle lives in Settings -> skkut-utils.  ComfyUI mounts the app
    // before /api/settings has finished loading, so getSettingValue()
    // returns undefined until the store is ready.  Report that as "unknown"
    // (null) instead of treating it as enabled: applying the OS theme before
    // the user's choice is readable overwrites their saved palette on
    // startup and reload.  After a grace period, fall back to the legacy
    // enabled-by-default behaviour for environments that never register
    // the setting (e.g. the web extension is not loaded).
    var _loadedAt = Date.now();
    var UNKNOWN_GRACE_MS = 15000;

    function _unknown() {
        return Date.now() - _loadedAt > UNKNOWN_GRACE_MS ? true : null;
    }

    function enabled() {
        try {
            var app = window.app;
            if (!app || !app.ui || !app.ui.settings ||
                typeof app.ui.settings.getSettingValue !== 'function') {
                return _unknown();
            }
            var v = app.ui.settings.getSettingValue(SETTING_ID);
            return v === undefined ? _unknown() : v !== false;
        } catch (_) {
            return _unknown();
        }
    }

    // Tell the Python side whether the feature is on, so it can pause the
    // OS polling thread (and its change logs) while disabled.
    var _lastReported = null;
    function reportEnabled(on) {
        if (on === null || on === _lastReported) return;
        _lastReported = on;
        try {
            fetch('/auto-dark-mode/state', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: on })
            }).catch(function() {});
        } catch (_) {}
    }

    var _lastApplied = null;
    var _lastLogTime = 0;

    function applyTheme(paletteId, silent) {
        try {
            var el = document.querySelector('#vue-app');
            if (!el || !el.__vue_app__) return false;
            var pinia = el.__vue_app__.config.globalProperties.$pinia;
            if (!pinia) return false;
            var ws = pinia._s.get('workspace');
            if (!ws || !ws.colorPalette || !ws.colorPalette.loadColorPalette) return false;

            // Skip if already set to this theme
            if (_lastApplied === paletteId && ws.colorPalette.activePaletteId === paletteId) {
                return true;
            }
            _lastApplied = paletteId;
            ws.colorPalette.loadColorPalette(paletteId);

            // Persist the setting so ComfyUI's own init doesn't override it
            try {
                var app = window.app;
                if (app && app.extensionManager && app.extensionManager.setting && app.extensionManager.setting.set) {
                    app.extensionManager.setting.set('Comfy.ColorPalette', paletteId);
                }
            } catch(_) {}

            // Only log if not silent and at least 5s since last log
            var now = Date.now();
            if (!silent && (now - _lastLogTime > 5000)) {
                _lastLogTime = now;
                serverLog('info', 'theme applied: ' + paletteId);
            }
            return true;
        } catch(e) {
            serverLog('error', 'applyTheme: ' + (e && e.message ? e.message : e));
            return false;
        }
    }

    // Watch for ComfyUI overriding our theme and silently fix it.
    // Do nothing while the setting is unreadable (null) or disabled.
    setInterval(function() {
        var on = enabled();
        reportEnabled(on);
        if (on !== true) return;
        if (_currentTheme === 'dark' || _currentTheme === 'light') {
            applyTheme(_currentTheme, true);  // silent — don't log
        }
    }, 3000);

    // Python-detected OS theme (embedded at server startup).  This is the
    // authoritative value on startup because Electron's matchMedia can
    // disagree with the real OS setting.  Updated by WebSocket pushes.
    var _currentTheme = "/*OS_THEME_PLACEHOLDER*/";

    function sync() {
        var on = enabled();
        reportEnabled(on);

        // Settings are still loading — retry shortly instead of applying the
        // OS theme over the user's saved palette.  Once the store is ready
        // this resolves to true/false and the retry stops.
        if (on === null) {
            setTimeout(sync, 1000);
            return;
        }
        if (!on) return;

        // Use the Python-provided theme if available, otherwise matchMedia.
        if (_currentTheme !== 'dark' && _currentTheme !== 'light') {
            _currentTheme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
        }
        applyTheme(_currentTheme);
    }

    function init() {
        // matchMedia listener
        var mq = window.matchMedia('(prefers-color-scheme: dark)');
        if (mq.addEventListener) mq.addEventListener('change', sync);
        else if (mq.addListener) mq.addListener(sync);

        // WebSocket listener (Python -> frontend push)
        (function reg() {
            if (window.app && window.app.api && window.app.api.addEventListener) {
                window.app.api.addEventListener('auto-dark-mode.theme-changed', function(e) {
                    var t = e && e.detail && e.detail.theme;
                    if (t === 'dark' || t === 'light') {
                        // Keep the value fresh even while disabled, so
                        // re-enabling applies the current OS theme.
                        _currentTheme = t;
                        if (enabled() !== true) return;
                        applyTheme(t);
                    }
                });
                serverLog('debug', 'ws listener registered');
            } else { setTimeout(reg, 500); }
        })();

        // Re-apply the theme when the user re-enables the feature in
        // Settings -> skkut-utils.
        (function regSetting() {
            var app = window.app;
            if (!app || !app.ui || !app.ui.settings ||
                !app.ui.settings.addEventListener) {
                setTimeout(regSetting, 500);
                return;
            }
            app.ui.settings.addEventListener(SETTING_ID + '.change', function() {
                // Report both directions so the backend stops polling as
                // soon as the feature is switched off.
                var on = enabled();
                reportEnabled(on);
                if (on === true) sync();
            });
        })();

        // Initial sync — ComfyUI's own init may override the theme,
        // so we retry once after a delay.
        setTimeout(sync, 2000);
        setTimeout(sync, 10000);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
"""

# =========================================================================
# HTTP routes + HTML injection middleware
# =========================================================================

try:
    from aiohttp import web
    from server import PromptServer

    _server = PromptServer.instance
    _app = getattr(_server, "app", None)

    # Serve the injected JS — embed the Python-detected OS theme so the
    # frontend uses it as the initial value (Electron's prefers-color-scheme
    # can disagree with the actual OS setting).
    _INJECTED_JS_WITH_THEME = _INJECTED_JS.replace(
        "/*OS_THEME_PLACEHOLDER*/",
        _detected,
    )
    async def _inject_js(_req):
        return web.Response(
            text=_INJECTED_JS_WITH_THEME,
            content_type="application/javascript",
        )
    _server.routes.get("/auto-dark-mode/inject.js")(_inject_js)

    # Log endpoint for JS diagnostics
    async def _log(request):
        try:
            if request.method == "POST":
                b = await request.json()
                msg, level = b.get("message", ""), b.get("level", "info")
            else:
                msg = request.query.get("msg", "")
                level = request.query.get("level", "info")
            getattr(_logger, level, _logger.info)("[skkut-utils/auto-dark-mode] [frontend] %s", msg)
        except Exception:
            pass
        return web.json_response({"ok": True})
    _server.routes.get("/auto-dark-mode/log")(_log)
    _server.routes.post("/auto-dark-mode/log")(_log)

    # The injected script reports the live setting here so the OS polling
    # thread can be paused (and its change logs silenced) while the feature
    # is disabled in Settings -> skkut-utils.
    async def _state(request):
        try:
            if request.method == "POST":
                body = await request.json()
                enabled = bool(body.get("enabled", True))
            else:
                enabled = request.query.get("enabled", "true").lower() != "false"
            if enabled:
                _auto_enabled.set()
            else:
                _auto_enabled.clear()
        except Exception:
            pass
        return web.json_response({"ok": True, "enabled": _auto_enabled.is_set()})
    _server.routes.get("/auto-dark-mode/state")(_state)
    _server.routes.post("/auto-dark-mode/state")(_state)

    # Middleware: inject <script> into the root HTML page.
    if _app is not None:
        @web.middleware
        async def _mw(request, handler):
            resp = await handler(request)
            is_html = (request.path == "/" or request.path.endswith(".html"))
            if resp.status == 200 and is_html:
                try:
                    if hasattr(resp, '_path'):
                        with open(resp._path, 'r', encoding='utf-8') as f:
                            body = f.read()
                    else:
                        body = await resp.text()
                    tag = '<script src="/auto-dark-mode/inject.js"></script>'
                    if tag not in body:
                        body = body.replace("</head>", tag + "</head>", 1)
                    return web.Response(text=body, content_type="text/html",
                                         status=resp.status)
                except Exception:
                    return resp
            return resp
        _app.middlewares.insert(0, _mw)

    _logger.info("[skkut-utils/auto-dark-mode] Routes and middleware registered.")
except Exception as _e:
    _logger.warning("[skkut-utils/auto-dark-mode] Route setup failed: %s", _e)
