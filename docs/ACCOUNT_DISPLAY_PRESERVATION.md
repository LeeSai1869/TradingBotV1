# Account display preservation

“Default for all charts” now applies to existing charts as well as previously unsaved charts. Saving it assigns an account-local server revision. Older chart/coin preferences remain stored, but a newer all-chart default takes precedence. A later explicit chart/coin save can customize that scope. Removing the all-chart default reveals the older saved scopes. No chart settings are deleted when a global default is saved.

The revision/precedence metadata lives in a separate table in the account display-preferences database; existing saved values remain intact. Legacy defaults retain their former precedence until the user explicitly saves “Default for all charts” once. The save selector initially follows the scope currently being used rather than silently returning to chart-only scope each time.

Eye-button visibility, feature removals and HUD visibility are saved in the account workspace. Browser/session storage is only a fallback. Restarting a native chart window or updating app code therefore restores the account's view state even with no browser storage. Styles, feature selection and parameters remain separate from hide/show state.

The Git code updater now creates a SQLite online backup of accounts/chart_preferences.sqlite3 in its private code-backup folder before stopping services or replacing app code. It verifies the copy with quick_check and retains the active database. No market/account database is replaced by the code update.

Regression coverage includes all-chart defaults overriding existing chart and coin settings, later explicit customizations, account isolation, retained original values, hidden EMA/HUD restored in a fresh browser context, daily separator behavior and verified settings backup with unchanged source bytes.
