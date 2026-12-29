//! JSON request/response types shared by the control server and tests.

use serde::{Deserialize, Serialize};

#[derive(Debug, Deserialize)]
pub struct Request {
    pub op: String,
    pub token: String,
    #[serde(default)]
    pub x: i32,
    #[serde(default)]
    pub y: i32,
    #[serde(default)]
    pub button: String,
    #[serde(default)]
    pub text: String,
    #[serde(default)]
    pub keys: String,
    #[serde(default)]
    pub direction: String,
    #[serde(default)]
    pub amount: i32,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub timeout_s: f32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Element {
    pub name: String,
    pub role: String,
    pub x: i32,
    pub y: i32,
    pub w: i32,
    pub h: i32,
    pub secure: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct WindowInfo {
    pub title: String,
    pub pid: u32,
    pub focused: bool,
}

#[derive(Debug, Serialize)]
pub struct ScreenshotReply {
    pub width: i32,
    pub height: i32,
    pub png_b64: String,
    pub elements: Vec<Element>,
    pub windows: Vec<WindowInfo>,
}
