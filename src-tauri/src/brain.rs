//! Spawn the Python brain and the control server, then speak JSON lines.

use crate::settings::{load_api_key, load_settings};
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, Manager};

pub struct BrainHandle {
    pub child: Child,
    pub stdin: ChildStdin,
    pub control: Option<Child>,
}

pub struct BrainState(pub Mutex<Option<BrainHandle>>);

fn python_bin() -> String {
    std::env::var("SOLUS_PYTHON").unwrap_or_else(|_| {
        if cfg!(windows) {
            "python".into()
        } else {
            "python3".into()
        }
    })
}

fn brain_dir(app: &AppHandle) -> PathBuf {
    if let Ok(resource) = app.path().resource_dir() {
        let bundled = resource.join("brain");
        if bundled.join("solus_brain").exists() {
            return bundled;
        }
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../brain")
}

fn control_bin() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let candidate = dir.join(if cfg!(windows) {
                "solus-control.exe"
            } else {
                "solus-control"
            });
            if candidate.exists() {
                return candidate;
            }
        }
    }
    PathBuf::from("solus-control")
}

pub fn start(app: &AppHandle) -> Result<(), String> {
    let mut control_port = String::new();
    let mut control_token = String::new();
    let mut control_child = None;

    if cfg!(windows) {
        let mut child = Command::new(control_bin())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("failed to start solus-control: {e}"))?;
        let stdout = child.stdout.take().ok_or("control stdout missing")?;
        let mut reader = BufReader::new(stdout);
        let mut line = String::new();
        reader
            .read_line(&mut line)
            .map_err(|e| format!("control ready line: {e}"))?;
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() != 3 || parts[0] != "READY" {
            return Err(format!("unexpected control greeting: {line}"));
        }
        control_port = parts[1].to_string();
        control_token = parts[2].to_string();
        let watch_app = app.clone();
        std::thread::spawn(move || {
            for next in reader.lines().map_while(Result::ok) {
                if next.starts_with("STOP") {
                    let _ = request(
                        &watch_app,
                        "stop",
                        json!({"reason": "Esc pressed twice"}),
                    );
                    break;
                }
            }
            let _ = request(
                &watch_app,
                "control_lost",
                json!({"reason": "control process exited"}),
            );
        });
        control_child = Some(child);
    }

    let settings = load_settings();
    let mut cmd = Command::new(python_bin());
    cmd.arg("-m")
        .arg("solus_brain")
        .arg("--stdio")
        .env("PYTHONPATH", brain_dir(app))
        .env(
            "SOLUS_DRY_RUN",
            if settings.dry_run { "1" } else { "0" },
        )
        .env("SOLUS_PLANNER_MODEL", &settings.planner_model)
        .env("SOLUS_FAST_MODEL", &settings.fast_model)
        .env("SOLUS_ACTION_CAP", settings.action_cap.to_string())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    if !control_port.is_empty() {
        cmd.env("SOLUS_CONTROL_HOST", "127.0.0.1")
            .env("SOLUS_CONTROL_PORT", &control_port)
            .env("SOLUS_CONTROL_TOKEN", &control_token);
    } else {
        cmd.env("SOLUS_FAKE_DESKTOP", "1");
    }
    if let Some(key) = load_api_key() {
        cmd.env("XAI_API_KEY", key);
    }

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("failed to start Python brain ({e}). Install Python 3.11+ and pip install the brain."))?;
    let stdin = child.stdin.take().ok_or("brain stdin missing")?;
    let stdout = child.stdout.take().ok_or("brain stdout missing")?;
    if let Some(stderr) = child.stderr.take() {
        std::thread::spawn(move || {
            let reader = BufReader::new(stderr);
            for _ in reader.lines() {}
        });
    }
    let app_handle = app.clone();
    std::thread::spawn(move || {
        let reader = BufReader::new(stdout);
        for line in reader.lines().map_while(Result::ok) {
            if let Ok(value) = serde_json::from_str::<Value>(&line) {
                let _ = app_handle.emit("solus://event", value);
            }
        }
    });

    let state = app.state::<BrainState>();
    *state.0.lock().unwrap() = Some(BrainHandle {
        child,
        stdin,
        control: control_child,
    });
    Ok(())
}

pub fn request(app: &AppHandle, method: &str, params: Value) -> Result<(), String> {
    let state = app.state::<BrainState>();
    let mut guard = state.0.lock().unwrap();
    let handle = guard.as_mut().ok_or("brain is not running")?;
    let msg = json!({"id": 1, "method": method, "params": params});
    writeln!(handle.stdin, "{msg}").map_err(|e| e.to_string())?;
    handle.stdin.flush().map_err(|e| e.to_string())?;
    Ok(())
}

pub fn shutdown(app: &AppHandle) {
    let state = app.state::<BrainState>();
    let mut guard = match state.0.lock() {
        Ok(guard) => guard,
        Err(_) => return,
    };
    if let Some(mut handle) = guard.take() {
        let _ = handle.child.kill();
        if let Some(mut control) = handle.control.take() {
            let _ = control.kill();
        }
    }
}
