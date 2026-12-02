# Multiple chart windows

Use File → New Chart Window, or Command+N on macOS (Ctrl+N on Windows/Linux).
Each chart has independent timeframe, symbol, viewport and loaded candle cache.
The chart server, candle databases and live feature runner are shared; opening a
window does not start another runner or replay. Global saved display settings
and account preferences remain shared, as before. A new window loads the normal
chart landing page; it does not clone another window's viewport.

Closing one window leaves the others running. On macOS, clicking the Dock icon
when there are no visible windows opens a chart again. Command+Q still quits the
whole desktop application. The normal native Edit/Window menus are preserved.

Each window adds a webview, chart/overlay rendering, local API polling and an
in-memory cache. More visible charts and heavy overlays increase CPU/GPU and RAM
usage. No fixed per-window performance estimate is claimed.

## Install native changes

These changes require rebuilding the Tauri shell, not just restarting the Python
chart service. Quit the old desktop app, then from Section_11_UI_UX/app run:

```sh
npm ci
npm run build -- --bundles app
open "src-tauri/target/release/bundle/macos/Trading Indicator.app"
```

The build needs the same Rust/Xcode tools used for the original macOS app.
Launch this newly built bundle when testing; a previously installed copy remains
unchanged until replaced. No market databases or user settings are modified.

The shared-server chart behavior is covered by browser_multiple_charts.py.
Native menus and Dock reopening require a macOS build/runtime check.
