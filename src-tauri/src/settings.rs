use serde::{Deserialize, Serialize};
use std::fs;
use std::path::PathBuf;

const SERVICE: &str = "Solus";
const KEY_USER: &str = "xai_api_key";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Settings {
    pub planner_model: String,
    pub fast_model: String,
    pub dry_run: bool,
    pub action_cap: u32,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            planner_model: "grok-4.5".into(),
            fast_model: "grok-4.20-0309-non-reasoning".into(),
            dry_run: true,
            action_cap: 25,
        }
    }
}

pub fn data_dir() -> PathBuf {
    let dir = dirs::data_dir()
        .unwrap_or_else(|| PathBuf::from("."))
        .join("Solus");
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn settings_path() -> PathBuf {
    data_dir().join("settings.json")
}

pub fn load_settings() -> Settings {
    let path = settings_path();
    fs::read_to_string(path)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

pub fn save_settings(settings: &Settings) -> Result<(), String> {
    let path = settings_path();
    let body = serde_json::to_string_pretty(settings).map_err(|e| e.to_string())?;
    fs::write(path, body + "\n").map_err(|e| e.to_string())
}

pub fn save_api_key(key: &str) -> Result<(), String> {
    let entry = keyring::Entry::new(SERVICE, KEY_USER).map_err(|e| e.to_string())?;
    if key.trim().is_empty() {
        let _ = entry.delete_credential();
        return Ok(());
    }
    entry.set_password(key.trim()).map_err(|e| e.to_string())
}

pub fn load_api_key() -> Option<String> {
    if let Ok(entry) = keyring::Entry::new(SERVICE, KEY_USER) {
        if let Ok(value) = entry.get_password() {
            if !value.is_empty() {
                return Some(value);
            }
        }
    }
    std::env::var("XAI_API_KEY").ok().filter(|s| !s.is_empty())
}

pub fn api_key_present() -> bool {
    load_api_key().is_some()
}
