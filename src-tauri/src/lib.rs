mod brain;
mod settings;

use brain::{request, shutdown, start, BrainState};
use settings::{api_key_present, load_settings, save_api_key, save_settings, Settings};
use serde_json::{json, Value};
use std::sync::Mutex;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Emitter, Manager, WindowEvent};

#[tauri::command]
fn get_settings() -> Settings {
    load_settings()
}

#[tauri::command]
fn update_settings(settings: Settings) -> Result<Settings, String> {
    save_settings(&settings)?;
    Ok(settings)
}

#[tauri::command]
fn set_api_key(app: AppHandle, key: String) -> Result<bool, String> {
    save_api_key(&key)?;
    let _ = request(&app, "set_api_key", json!({"key": key}));
    Ok(api_key_present())
}

#[tauri::command]
fn has_api_key() -> bool {
    api_key_present()
}

#[tauri::command]
fn brain_call(app: AppHandle, method: String, params: Option<Value>) -> Result<(), String> {
    request(&app, &method, params.unwrap_or(json!({})))
}

#[tauri::command]
fn stop_all(app: AppHandle) -> Result<(), String> {
    request(&app, "stop", json!({"reason": "ui stop"}))
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .manage(BrainState(Mutex::new(None)))
        .setup(|app| {
            let show = MenuItem::with_id(app, "show", "Show Solus", true, None::<&str>)?;
            let stop = MenuItem::with_id(app, "stop", "Stop (kill switch)", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show, &stop, &quit])?;
            let mut tray = TrayIconBuilder::new().menu(&menu).tooltip("Solus");
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            let _tray = tray
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show" => {
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.set_focus();
                        }
                    }
                    "stop" => {
                        let _ = request(app, "stop", json!({"reason": "tray stop"}));
                    }
                    "quit" => {
                        shutdown(app);
                        app.exit(0);
                    }
                    _ => {}
                })
                .build(app)?;

            if let Err(err) = start(app.handle()) {
                let _ = app.emit("solus://event", json!({"event": "error", "message": err}));
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_settings,
            update_settings,
            set_api_key,
            has_api_key,
            brain_call,
            stop_all
        ])
        .run(tauri::generate_context!())
        .expect("error while running Solus");
}
