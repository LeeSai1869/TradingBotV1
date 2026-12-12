# Desktop and Android delivery on the Intel Mac

Use the existing Git updater. This installs a small, verified Intel notification helper alongside the existing app and updates source/assets. It retains the trading runtime, market data, accounts, and phone registrations. The helper was built and checked on Intel macOS; no full application installer is needed.

In the chart, sign in to the account used on the phone. Open Alerts, click Allow desktop notifications, accept macOS permission, then Test desktop notification. Installation itself never requests permission or sends a notification. Delivery continues through the backend when the chart is closed. macOS Focus and notification settings can suppress banners even when macOS accepts a request. The admin account in the reported profile has BUY and SELL switched off; enable the desired directions there or use the existing Master account, whose directions are enabled.

## Android configuration

The retained phone registration cannot replace the Firebase sender credential. Configure this on the Intel Mac; the original computer is unnecessary.

1. Open the existing Trading Alerts project in https://console.firebase.google.com. Under Project settings / General, download google-services.json for com.tradingindicator.alerts. Under Service accounts, generate and download a new private key for that same project.
2. Keep both files local. Never commit or paste the private key into chat.
3. From ~/TradingIndicator-Source run `python3 Section_14_Operations/notifications/setup_notifications.py --android`. Enter the existing phone server HTTPS address and select the downloaded files when prompted. Do not invent a new address or sign out of the phone merely to inspect it.
4. The setup validates the matching project, installs an isolated Google transport, and stores private configuration under the active profile with restricted permissions. It does not replace the app's Python runtime, formulas, databases, or device registrations. The background delivery worker discovers it automatically.
5. In Alerts, click Test phone notification while signed into the phone's account. This creates a clearly labeled connection-test event, not a trade. Firebase acceptance does not prove that Android displayed a notification: confirm it on the phone and check Android notification permission.

The HTTPS address must match the address retained by the phone. Push sending requires outbound connectivity to Google; phone login/history also requires the HTTPS server to reach this Intel backend. Neither a source checkout nor this setup creates a public HTTPS endpoint.

Read-only diagnostics: `python3 -m Section_13_Development.diagnostics.notification_status --data-dir "$HOME/TradingIndicatorData"`. Reports describe configuration and delivery readiness; no private key contents are printed. Default diagnostics select the installed profile when present, avoiding an empty source-folder profile.
