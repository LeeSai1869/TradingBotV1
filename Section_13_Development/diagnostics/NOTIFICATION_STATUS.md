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
