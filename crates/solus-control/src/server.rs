//! Loopback JSON-lines control server.

use crate::backend::{native_backend, Backend};
use crate::protocol::Request;
use crate::redact::redact_request_for_log;
use rand::RngCore;
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::{Arc, Mutex};

const MAX_REQUEST_LINE: u64 = 1_048_576;

pub fn tokens_equal(got: &str, expected: &str) -> bool {
    let a = got.as_bytes();
    let b = expected.as_bytes();
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (x, y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
}

pub fn random_token() -> String {
    let mut bytes = [0u8; 24];
    rand::thread_rng().fill_bytes(&mut bytes);
    let mut out = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        out.push_str(&format!("{b:02x}"));
    }
    out
}

pub fn bind_local() -> std::io::Result<(TcpListener, u16)> {
    let listener = TcpListener::bind("127.0.0.1:0")?;
    let port = listener.local_addr()?.port();
    Ok((listener, port))
}

pub fn serve(listener: TcpListener, token: String) -> std::io::Result<()> {
    let backend = Arc::new(Mutex::new(native_backend()));
    for stream in listener.incoming() {
        let stream = stream?;
        let token = token.clone();
        let backend = Arc::clone(&backend);
        std::thread::spawn(move || {
            let _ = handle_client(stream, &token, backend);
        });
    }
    Ok(())
}

fn handle_client(
    stream: TcpStream,
    token: &str,
    backend: Arc<Mutex<Box<dyn Backend>>>,
) -> std::io::Result<()> {
    let mut reader = BufReader::new(stream.try_clone()?.take(MAX_REQUEST_LINE));
    let mut line = String::new();
    reader.read_line(&mut line)?;
    let reply = if line.len() as u64 >= MAX_REQUEST_LINE && !line.ends_with('\n') {
        json!({"error": "request too large"})
    } else {
        match serde_json::from_str::<Request>(&line) {
            Ok(req) if tokens_equal(&req.token, token) => dispatch(&req, backend),
            Ok(_) => json!({"error": "unauthorized"}),
            Err(e) => json!({"error": format!("bad request: {e}")}),
        }
    };
    let mut stream = stream;
    writeln!(stream, "{reply}")?;
    Ok(())
}

pub fn safe_app_name(name: &str) -> bool {
    let trimmed = name.trim();
    if trimmed.is_empty() || trimmed.len() > 60 {
        return false;
    }
    !trimmed.chars().any(|c| {
        matches!(c, '&' | '|' | '<' | '>' | '^' | '%' | '!' | '`' | '$' | ';' | '\n' | '\r' | '"' | '\'')
    })
}

fn dispatch(req: &Request, backend: Arc<Mutex<Box<dyn Backend>>>) -> Value {
    eprintln!("{}", redact_request_for_log(&req.op, &req.text));
    let mut backend = backend.lock().expect("backend lock");
    let result: Result<Value, String> = match req.op.as_str() {
        "screenshot" => backend.screenshot().map(|s| serde_json::to_value(s).unwrap()),
        "click" => backend
            .click(req.x, req.y, if req.button.is_empty() { "left" } else { &req.button })
            .map(|_| json!({"ok": true})),
        "type" => backend.type_text(&req.text).map(|_| json!({"ok": true})),
        "hotkey" => backend.hotkey(&req.keys).map(|_| json!({"ok": true})),
        "scroll" => backend
            .scroll(
                if req.direction.is_empty() {
                    "down"
                } else {
                    &req.direction
                },
                if req.amount == 0 { 3 } else { req.amount },
            )
            .map(|_| json!({"ok": true})),
        "open_app" => {
            if !safe_app_name(&req.name) {
                Err("app name rejected".into())
            } else {
                backend.open_app(&req.name).map(|_| json!({"ok": true}))
            }
        }
        "focus_window" => backend.focus_window(&req.name).map(|_| json!({"ok": true})),
        "wait_for_window" => backend
            .wait_for_window(&req.name, if req.timeout_s <= 0.0 { 5.0 } else { req.timeout_s })
            .map(|_| json!({"ok": true})),
        "foreground" => backend.foreground_title().map(|title| json!({"title": title})),
        "list_windows" => backend
            .list_windows()
            .map(|w| json!({"windows": w})),
        other => Err(format!("unknown op {other}")),
    };
    match result {
        Ok(v) => v,
        Err(e) => json!({"error": e}),
    }
}
