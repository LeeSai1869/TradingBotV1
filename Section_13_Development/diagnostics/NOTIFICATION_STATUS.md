# Desktop and mobile notification status

Run in the same project Python environment as the chart backend:

```sh
python3 Section_13_Development/diagnostics/check_notifications.py
```

Use `--user USERNAME` to limit account output. This reads the existing alert DB
without opening the normal schema-writing connection. It does not create events,
register devices, send test notifications or print device tokens/private keys.

Check the pipeline in order:

1. `signal_subscription_saved`, enabled rules and `enabled_statuses`: no saved
   subscription means default automatic BUY/SELL rules have not been enabled for
   that account. A waiting-for-features status is upstream of device delivery.
2. Event count/latest event age: an old latest event does not by itself prove a
   fault; no new matching condition may have occurred. Check the specific rules.
3. Desktop `notify`/`app`, mobile switches and coin/timeframe overrides.
4. Android/Web Push readiness, device registration, enabled switch, retry/errors.
   A device cursor includes skipped/expired events; it does not prove receipt.
5. Phone/desktop OS permissions, notification channels and backend availability.
   Readiness here uses the diagnostic Python environment, which must match the
   running backend. This command cannot inspect OS permissions on the phone.

New subscriptions and newly created alert rules start at their registration
watermark. Loading historical signals is silent. Push events expire after five
minutes. Keep the chart backend awake/online; a connected inbox alone does not
prove background push is configured.

## Historical chart reader regression

The historical chart forward-page reader is named `read_state_page_after` and
returns a packet. The alert reader remains `read_state_after(symbol, interval,
after_ms, limit)` and returns a list of canonical bars. Defining both with the
same Python name overwrote the alert contract and caused every closed rule to
report `Evaluation error: TypeError`. Installing the corrected reader names and
restarting the chart backend restores evaluation without deleting rules,
subscriptions, device registrations or saved event cursors. The runner service
and native desktop bundle do not need rebuilding for this fix.

## Queued events after edits/deletion

Live delivery checks that the generating rule still exists, that its revision
matches (legacy events compare creation time), and that a closed-candle signal
is no more than five minutes old by its actual signal time. One-shot rules are
still eligible after firing; deleting/editing them cancels queued alarms. Old
history is preserved and its cursor advances without sound/banner/push. Push
senders recheck immediately before submitting to the provider, and skip up to
100 obsolete entries per bounded pass without spending the ten-send budget.
An already submitted OS/provider notification cannot be recalled by this check.

Native desktop permission now comes from the Tauri notification plugin; a
WebView's browser Notification permission does not gate native banners. Denial
or IPC failures are visible in the Alerts status area. Enable desktop
notifications from the explicit Alerts settings button when permission is not
already granted. Quit/reopen the chart app to load updated JavaScript. The
installed shell must already contain the notification plugin/capabilities.

`newest_custom_rules`, `latest_event_samples`, and each device's
`next_batch_delivery` help separate generation, current text, queued cancellation
and actual delivery. Diagnostics do not send a test alarm or modify settings.
