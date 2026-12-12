# Live candle lane and installed-app code updates

The old single cycle gave downloads a two-second slice, then ran feature,
classification, decision, event and up to ten seconds of refill work. A slow
network could repeatedly exhaust that slice before many symbols were visited.

Production now starts a recent-candle lane before the normal calculation loop.
Four bounded I/O workers run independently of replay, with per-request six-second
timeouts, an eight-second pair deadline, retry backoff and calendar-close checks.
Each pair has a mutex shared with history downloads, and commits retain Core's
existing policy/writer guards and closed-candle validation. Active chart hints
receive the next available slot; they never enable paused symbols/timeframes.
Extra historical refill yields while the live lane has pending work. Existing
chronological feature checkpoints, stateful formulas and stored decisions remain
authoritative; missing historical features are not invented from a short window.

Cold independent EMA projection is no longer on the HTTP response path for the
chart or provisional quotes. Background projection reads short raw pages and
releases SQLite readers before calculation, revalidating the prefix before
publishing it. Already valid committed v3 EMA packets can display immediately.
An unresolved cold EMA can still require warm-up and a subsequent chart poll.

Normal chart switching requests the latest **stored** candles, not a fixed date.
Exchange/network outages can still make those candles stale. Timeframe switches
reset price autoscaling and horizontal spacing. BTC strategy research controls
are unregistered from the chart; research files remain available. Notification
permission details stay in Alerts settings, and automatic saves have no permanent
success message in the toolbar.

`state/live_ingest.json` and the app's `--status` command expose lane activity,
code revision and formula fingerprint. Use timestamps and successive reports to
measure real deployment performance; unit/browser tests cannot certify latency
on the physical Intel Mac or its network.

## Updating the existing primary app

The normal Git updater now invokes `apply_code_update.py` when a code manifest is
present. It copies only checksum-listed Python/JS/CSS/HTML files into the existing
source-mode app bundle, keeping its native runtime. It backs up previous code,
stops the supervisor, validates imported code revision/capabilities and the exact
formula fingerprint with a read-only installed-executable invocation, then restores
background startup. Failure restores the code backup. Database/account paths are
never patch destinations. Native launcher/runtime changes would still require a
separate base update; this patch changes only external modules/assets.

Code updates leave the native base bundle version unchanged. The `code_version`
and `code_revision` fields in `--status` identify the active source update.

```
cd "$HOME/TradingIndicator-Source" &&
git -c http.version=HTTP/1.1 pull --ff-only &&
bash Section_14_Operations/updates/update-intel.command
```

The code updater uses macOS developer-tools Python already supplied with the
Git development setup, and requests the administrator password only to replace
app-owned code. It does not download or reinstall a runtime package.

## Progressive chart loading (code 0.6.7)

On an ordinary chart switch, `/api/bars?defer_overlays=1` returns stored
features without waiting for higher-frame zones, FVG inventory, liquidity or
volume profile. The browser then requests `/api/chart_overlays` independently;
that request reads only one price row plus the requested overlay sources,
without rereading the full feature window or recomputing its analysis.
Generation, symbol/timeframe and storage-epoch checks discard superseded
responses. A slow optional request cannot prevent stored indicators rendering.
Existing history paging and regular stored-edge polls retain their contracts.

Slow responses (500 ms or more) log `[chart-load]` with Core read and encoding
times; stored-page timings separate candles, features, decisions and analysis.
These timings diagnose the actual Intel data path; disposable fixture tests do
not establish a latency guarantee on the user's database. Missing/replaying
feature rows remain unavailable rather than being manufactured by the UI.

## Restored HUD and analysis delivery (code 0.6.8)

Restoring a saved chart now publishes the settings-change event that the HUD
needs to update its DOM visibility. Previously the saved HUD value was restored
in Composer but its visible element could remain at the startup default. The
fresh-account-context browser regression now checks hiding the HUD, restarting,
and isolation from a different user.

The initial stored-feature response also defers decision/confidence/opportunity
reconstruction to `/api/chart_analysis`. That endpoint runs the unchanged
canonical analysis and returns its outputs separately. Epoch, chart-generation
and candle-value checks prevent stale results from replacing a different chart.
A new render revision ensures the arriving analysis actually redraws markers.
Historical paging and regular live stored-edge polls retain their full analysis.

Opening the existing Strategy Analyzer also checks retained research archive and
source report `configs`/`strategy_configs` folders. It validates definitions with
the existing analyzer, adds missing content-addressed saves, and logs discovery
counts. Originals and existing saves are retained; finding a transferred copy is
required—this cannot recreate a strategy whose only copy was not transferred.
Recovery never selects a strategy for execution or starts the paper worker.

## Research editor (code 0.6.9)

The code updater now also permits the research UI asset directory and the exact
offline `Section_8_Decision_Engine/strategy_analyzer.py` module. Other Section 8
runtime files remain outside its allowlist. Import verification requires the new
entry-routing helper as well as the existing live-ingest/EMA capabilities. The
feature formula fingerprint remains unchanged.

## Research field picker (code 0.6.10)

`+DI`, `DI+`, `DI Plus`, `DI`, `-DI` and `DI Minus` now search consistently;
DI measurements are ranked before other matches for DI queries. An empty catalog
reports loading/data errors instead of incorrectly suggesting another field name.

Memory-mode `/api/fields` reads field definitions directly from stored SQLite
schemas without loading candles, replaying features, or scanning engine histories.
The picker can populate while the heavier input preview is loading or failed.
Schema-only entries explicitly carry unknown sample coverage; they do not imply
that every candle has a valid calculated value. The full preview still supplies
sample coverage and additional stored engine outputs when it finishes.

The existing app's workspace launcher checks a lightweight capabilities endpoint
before reusing an independently running research server; an older incompatible
server is retained while a compatible workspace opens on another loopback port.
The code update additionally permits the exact read-only strategy-memory and
research-workspace modules. It still excludes other decision runtime files.

## Drawing input and price-axis shortcut (code 0.6.11)

Saved drawing movement now tracks pointer movement/release at the document in
addition to the SVG. Failed/lost SVG capture does not discard the drag; actual
pointer cancellation and window blur still cancel safely. Intentional position
locks remain respected, with Lock/Unlock available in Drawing actions.

Hover near the right price axis in the main price pane to reveal a plus button.
It creates exactly one horizontal line at the hovered price in the current
coin/timeframe collection. It uses the existing save, undo and account ownership
paths. It does not operate on lower indicator panes or during an active drawing.

Browser regressions cover a saved borderless zone and a horizontal line after
styling, simulated capture failure/loss, one-click creation and restart
persistence. Existing zone interior pass-through and cross-frame editing tests
also pass. These tests exercise Chromium, not the user's physical Mac WebKit.
