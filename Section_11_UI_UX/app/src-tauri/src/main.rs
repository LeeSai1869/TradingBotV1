// Trading Indicator — desktop shell
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::atomic::{AtomicU64, Ordering};
use tauri::{menu::{Menu, MenuItem, Submenu}, WebviewWindowBuilder};

static NEXT_WINDOW: AtomicU64 = AtomicU64::new(1);

fn new_chart(app: &tauri::AppHandle) -> tauri::Result<()> {
    let number = NEXT_WINDOW.fetch_add(1, Ordering::Relaxed);
    // The existing local server and calculation runner are shared. Never spawn
    // another backend; use the same configured server address as the main window.
    let url = app.config().app.windows[0].url.clone();
    WebviewWindowBuilder::new(app, format!("chart-{number}"), url)
        .title(format!("Trading Indicator — Chart {number}"))
        .inner_size(1400.0, 900.0)
        .min_inner_size(900.0, 600.0)
        .build()?;
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_notification::init())
        .menu(|app| {
            // Keep the native Edit, Window and application menus intact.
            let menu = Menu::default(app)?;
            let new = MenuItem::with_id(app, "new-chart", "New Chart Window", true,
                                        Some("CmdOrCtrl+N"))?;
            let mut found = false;
            for item in menu.items()? {
                if let Some(file) = item.as_submenu() {
                    if file.text()?.replace('&', "") == "File" {
                        file.prepend(&new)?;
                        found = true;
                        break;
                    }
                }
            }
            if !found {
                menu.prepend(&Submenu::with_items(app, "File", true, &[&new])?)?;
            }
            Ok(menu)
        })
        .on_menu_event(|app, event| {
            if event.id().as_ref() == "new-chart" {
                if let Err(error) = new_chart(app) {
                    eprintln!("Could not open chart window: {error}");
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building Trading Indicator app")
        .run(|app, event| {
            #[cfg(target_os = "macos")]
            if let tauri::RunEvent::Reopen { has_visible_windows: false, .. } = event {
                if let Err(error) = new_chart(app) {
                    eprintln!("Could not reopen chart window: {error}");
                }
            }
            #[cfg(not(target_os = "macos"))]
            let _ = (app, event);
        });
}
