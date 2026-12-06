# Drawing layers

Click a drawing, open **Layers** in its compact toolbar, choose **Drawing layer**,
and Apply. Foreground is above candles. Background is painted by a native chart
primitive with bottom z-order, below candle bodies, wicks, indicators and the grid.
Simply lowering an HTML/SVG z-index is not used as a substitute.

The setting is per drawing and survives account saves, reloads, copy and duplicate.
Older drawings keep their foreground appearance. Background geometry and editor
handles use the same timestamp/price projection; selected handles remain visible
in front so background drawings can still be edited. Normal hover over selected or unselected drawings/handles passes through
to the chart's price crosshair; pointer-down geometry hit testing handles edits. Right-click can reopen the compact toolbar.

Choosing a drawing tool clears the old selection. A dedicated placement layer
receives both anchors above existing drawings; existing surfaces/handles cannot
intercept them. Placement previews and the Mac's movable toolbar are preserved.

The background renderer requests a redraw only when projected geometry changes.
It does not start polling, fetch market data or recalculate features. Native chart
panes clip the background to the price pane; it does not cover lower indicators.

Fibonacci labels align to the right endpoint of each level (clamped to the visible
price pane), including native background rendering.

Drawing shortcuts work with the compact drawing toolbar open: Delete/Backspace
removes the selection; locked drawings request confirmation. Ctrl+C/V and
Command+C/V copy/paste within the chart; copy also supplies a native clipboard
payload. Typing in input fields and other dialogs retains normal editing keys.
