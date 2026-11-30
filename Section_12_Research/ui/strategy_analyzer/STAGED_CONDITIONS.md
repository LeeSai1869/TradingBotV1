# Trigger and Activate in offline replay

Each condition has a role. Existing conditions default to **Activate**.

The Trigger group arms its branch when its conditions match together. The setup
remains armed without a time expiry, even when those conditions later become
false. The Activate group then determines when that branch produces a simulated
BUY or SELL signal. AND/OR/NOT grouping is preserved separately within each role;
review the preview when mixing roles inside groups. At least one Activate
condition is required.

Activation may occur on the same or a later candle close (default), or only on a
later close. Execution remains at the next contiguous candle open. Only the side
currently awaited can arm. A side change or missing/invalid price candle clears
pending setups. The report records arming, activation, resets, and original
trigger inputs separately from activation-time inputs.

For a trailing SELL, choose **Profit threshold only** to avoid adding an indicator
condition. Choose **Profit threshold + indicator conditions** for conditional
eligibility. Search is inside each condition field dropdown.

These controls configure offline analyzer replay; they do not activate a live bot.
Stored-memory analysis requires a compatible feature generation. A selective
repair targeting the current formulas leaves unrelated stored fields usable. Core
repair masks hide affected cells until their repair cursor passes them. Unknown
generations remain blocked, and analytical engine context keeps its stricter
generation checks. All-unknown BUY evaluation is reported as BLOCKED_INPUTS,
with unavailable return/balance cards rather than a zero-return result. No values
are recalculated or written by this reader.

The accompanying current-move-v2 pivot update needs one automatic targeted
historical repair. Its geometry differs from confirmed-pair-v1, so the old partial
pivot checkpoint cannot be reused. Unrelated live indicators and the fair repair
scheduler retain their existing paths. Do not delete databases or manually reset
replay progress.

## Test periods

Full Life is the default and leaves the replay unbounded, using all available
history per selected coin. Past 6 Months, Past Year, Past 2 Years, and Past 4 Years
use calendar months ending at the selected source’s latest candle, rounded up
to the next UTC minute when necessary. Batch coins share those boundaries.
Shorter histories are not filled with invented data. Custom dates remain editable,
and the selected preset is retained with the browser draft.

## Execution timing controls

Each regular BUY/SELL branch visibly selects **Open of the next candle after
activation closes** and saves `execution_timing: next_open`. This is the supported
closed-candle execution mode. The Trigger activation dropdown separately controls
whether the trigger and activation may match on the same close or require a
later close; its labels also state the next-open fill. Older configurations
without execution_timing keep the same next-open behavior. Trailing SELL and
take-profit branches instead show **Standing exit**, since their price orders
can fill within a candle. The built-in risk stop also remains a standing exit.

## Additional hard stop in offline tests

The execution panel exposes the additional hard stop independently from SELL
branches. **Off — use configured SELL exits only** saves hard_stop_pct: null.
**On** saves a net loss percentage. **Keep existing source default** preserves
older strategies' behavior, including the former 0.5% spot-source hard stop.
New blank strategies explicitly disable the additional stop. Existing strategies
are not silently changed: select Off and save to run a take-profit-only test.
The report header states the resolved setting. With no hard stop, a target that
is never reached leaves the simulated position open; losses are not converted
into completed wins. This setting changes offline replay only.

## Waiting candle evidence

Waiting candle evaluations counts every close at which a branch is armed but
cannot activate, including the trigger close itself when it does not activate.
It is not a setup count. Click its count in Branch coverage to filter the
**Waiting for Activate — candle evidence** table. Inspect a candle to see OHLC,
trigger knowledge time, activation-check time, candles since trigger, predicate
operands, PASS/FAIL/UNKNOWN, missing reasons, and logical group paths. The full
group expression governs acceptance; NOT inverts its child. Later-close-only
restrictions are identified separately from failed conditions. All waiting rows
are retained in JSON; the table pages through 25 at a time. Download waiting
evidence JSON exports the full list. Older reports require rerunning to populate
this evidence. Changing display timezone also updates this table.

## Instant activation and conditional groups

Activation mode now has three explicit choices:

- Instant (`same_only`): Trigger and Activate must match on the same close. A
  failed or unknown activation discards that setup immediately. No later candle
  can activate it; a new trigger match is required. Rejections are counted
  separately from waiting evaluations and recorded in instant_rejections.
- Allow delayed (`same_or_later`): preserve the existing remembered setup,
  checking activation at the same close and subsequent eligible closes.
- Delayed only (`later`): preserve the existing later-close-only restriction.

Existing saved strategies retain their selected timing; no implicit migration.
Regular execution remains next-candle-open. Input candle identifies the left
operand's lag and Comparison candle the right operand's lag. These are relative
to the candle currently being evaluated, not frozen trigger-time operands.

Use **+ IF / THEN / ELSE** in any AND/OR group. The entire conditional has one
role (Trigger or Activate); its guard and both outcomes inherit that role,
including nested conditions. At the stage evaluation candle, IF true evaluates
THEN, IF false evaluates ELSE, and IF unknown yields unknown. The unselected
outcome is not evaluated. This is a conditional predicate, not a separate order
or a change to position state. Existing AND/OR/NOT logic and next-open execution
are retained. Waiting inspection records the IF guard and selected outcome.

## Direct THEN / ELSE outcomes

Each THEN and ELSE offers Check further conditions, Activate (no further
conditions), and Do nothing. In a Trigger-role group the direct passing choice
is named Trigger met. Direct outcomes serialize as result: true/false and are
visible in previews, trade rule text, and activation evidence. An unavailable IF
still returns unknown and cannot choose the direct ELSE action. A passing
outcome satisfies this IF group; it does not bypass other AND conditions or
change next-open execution. Existing conditional rules retain their conditions.
Switching outcomes back to conditions during the same edit restores that outcome's
previous condition draft. Saving a direct outcome retains the direct result.

## Take-profit-only SELL

Selecting Take profit defaults to Profit target only — no indicator needed.
Enter the net percentage; there is no mandatory indicator or IF group. The
configuration stores the existing price.close available predicate, so target
execution semantics do not change. Profit target + indicator conditions remains
available for conditional targets and restores the retained condition editor.
Existing saved conditional take-profit rules keep their configured predicates.
Target-only mode is inferred on reload/import from the unconditional predicate.
Additional hard-stop settings remain independent and are not altered here.

## THEN / ELSE exit actions

In an Activate-role SELL IF group, THEN and ELSE also offer Take profit and
Trailing SELL. Set the target net percentage, or trailing activation net
percentage and distance, directly in that outcome. Check further conditions,
Activate, and Do nothing remain available. These actions are not BUY outcomes or
Trigger-only outcomes. They must be selected by an IF branch, not an IF guard.

The analyzer compiles the selector into ordinary alternative SELL exit rules.
The selected action's IF guard and any surrounding AND conditions are evaluated
at the completed candle; standing eligibility starts from the following candle,
without reading the current candle's future close. Missing IF data selects
neither action. An already armed trailing stop stays armed until position exit,
even if the IF later selects another outcome. A newly eligible take-profit
order can also exit the position according to the existing OHLC execution model.
Hard-stop settings remain independent and unchanged.

Use one conditional exit selector per SELL branch, optionally nested within its
THEN/ELSE paths and gated by AND conditions. OR/NOT combinations around exit
actions and multiple sibling exit selectors are rejected to avoid ambiguous
orders; use alternative SELL branches instead. The unchanged source strategy is
retained in the report. Expanded execution branches identify THEN/ELSE and action
in branch coverage, accepted SELLs, and trade inspection, with exit parameters.
This is offline replay; no live bot orders or runner data are changed.

## IF outcomes that permit activation when the guard is false

A direct PASS in ELSE means the IF group passes when the guard is false; it is
not an instruction to ignore that case. THEN PASS + ELSE PASS consequently
passes for either known guard result. The editor and report now warn about this
combination. Choice labels explicitly say Activate when IF is true/false. Newly
added IF groups default ELSE to Do nothing. Existing saved configurations are
never rewritten automatically. To require IF conditions to filter a signal, use
THEN Activate (or further conditions) and ELSE Do nothing. Ordinary three-valued
logic still applies: false AND unknown is false, so a known false guard may
select ELSE even when other operands are missing; unknown guards select neither.
