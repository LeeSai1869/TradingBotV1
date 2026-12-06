# Tested integration for the saved Mac UI

Base: `65ddb2bdb` preserved the Mac's drawing implementation and stylesheet.
Helper snapshot: `1d3edc88cb1ade85a90078371e7615a573540b43` adds the three previously
untracked price-change/workspace source helpers. The integration is based on that
snapshot, not an older generic UI. The movable compact toolbar/submenus, previews,
Fibonacci extension behavior, timestamp projection and left-scale offset remain.

This consolidated patch supersedes applying `924fe00`, `97bf650`, `f9083ac`, and
`042bba5` separately on this Mac baseline. Do not re-run that old installer after
installing the consolidated integration. The feature-replay scheduler fix is a
separate patch (`dbf3d50`); it is not reverted or duplicated here.

Included: fixed-range volume profile; independent rectangle fill/color/border and
50% midpoint; native foreground/background drawing layers; hover crosshair through
selected/unselected drawings and handles; native click/drag handle editing;
placement over other drawings; right-end Fibonacci labels; optional daily session
breaks. Account drawing revisions, timeframe visibility and copy/duplicate remain.

The three formerly untracked helpers must first be saved in the Mac's normal Git
index/local history before cherry-picking this patch; otherwise Git will protect
them from overwrite. Installer commands must preserve edits in a local commit,
stop on unexpected conflicts, and never use ours/theirs wholesale or hard reset.
The prior cherry-pick has been aborted on the Mac, restoring its saved UI.

Price-change and fixed-range profile storage reads now pass through public Core
gateway functions, retaining the existing price-change payload. EMA field lookup
and live-preview gateway changes retain the same calculation implementation.
The production feature signature was verified unchanged:
`dfd29eef538cd4ce3a2be0090b4b40511c5395645c11e97b4db7b64ceae33c81`.
No feature replay is requested by the UI update.

Verification includes native canvas pixels: opaque foreground fill covers a candle,
whereas the same background fill preserves the original candle pixel. Browser
checks exercise selected-drawing crosshair/handle editing, overlapping placement,
account reload, session preference persistence, right-aligned Fib labels, existing
compact toolbar controls and range-profile data/settings. Full numerical/native
release gates remain distinct from the portable verification foundation.

Added session breaks: Settings → General → Chart → Daily session breaks, UTC by
default, optional timezone/color. Preferences persist with existing chart settings.
Breaks are calendar-day boundaries on intraday charts, not exchange opening hours.
