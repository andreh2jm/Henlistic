//! Desktop backend trait plus a fake implementation for non-Windows and tests.

use crate::image_ops::{black_out, encode_png, fake_frame};
use crate::protocol::{Element, ScreenshotReply, WindowInfo};
use base64::Engine;

pub trait Backend: Send {
    fn screenshot(&mut self) -> Result<ScreenshotReply, String>;
    fn click(&mut self, x: i32, y: i32, button: &str) -> Result<(), String>;
    fn type_text(&mut self, text: &str) -> Result<(), String>;
    fn hotkey(&mut self, keys: &str) -> Result<(), String>;
    fn scroll(&mut self, direction: &str, amount: i32) -> Result<(), String>;
    fn open_app(&mut self, name: &str) -> Result<(), String>;
    fn focus_window(&mut self, name: &str) -> Result<(), String>;
    fn wait_for_window(&mut self, name: &str, timeout_s: f32) -> Result<(), String>;
    fn foreground_title(&mut self) -> Result<String, String>;
    fn list_windows(&mut self) -> Result<Vec<WindowInfo>, String>;
}

pub struct FakeBackend {
    pub opened: Vec<String>,
    pub focused: String,
}

impl Default for FakeBackend {
    fn default() -> Self {
        Self {
            opened: Vec::new(),
            focused: "Solus Fake Desktop".into(),
        }
    }
}

impl Backend for FakeBackend {
    fn screenshot(&mut self) -> Result<ScreenshotReply, String> {
        let width = 640;
        let height = 400;
        let (rgb, elements) = fake_frame(width, height);
        let png = encode_png(width as u32, height as u32, &rgb)?;
        Ok(ScreenshotReply {
            width,
            height,
            png_b64: base64::engine::general_purpose::STANDARD.encode(png),
            elements,
            windows: self.list_windows()?,
        })
    }

    fn click(&mut self, _x: i32, _y: i32, _button: &str) -> Result<(), String> {
        Ok(())
    }
    fn type_text(&mut self, _text: &str) -> Result<(), String> {
        Ok(())
    }
    fn hotkey(&mut self, _keys: &str) -> Result<(), String> {
        Ok(())
    }
    fn scroll(&mut self, _direction: &str, _amount: i32) -> Result<(), String> {
        Ok(())
    }
    fn open_app(&mut self, name: &str) -> Result<(), String> {
        self.opened.push(name.to_string());
        self.focused = name.to_string();
        Ok(())
    }
    fn focus_window(&mut self, name: &str) -> Result<(), String> {
        self.focused = name.to_string();
        Ok(())
    }
    fn wait_for_window(&mut self, name: &str, _timeout_s: f32) -> Result<(), String> {
        self.focused = name.to_string();
        Ok(())
    }
    fn foreground_title(&mut self) -> Result<String, String> {
        Ok(self.focused.clone())
    }
    fn list_windows(&mut self) -> Result<Vec<WindowInfo>, String> {
        Ok(vec![WindowInfo {
            title: self.focused.clone(),
            pid: 1,
            focused: true,
        }])
    }
}

pub fn apply_blackout(rgb: &mut [u8], width: i32, height: i32, elements: &[Element]) {
    black_out(rgb, width, height, elements);
}

pub fn native_backend() -> Box<dyn Backend> {
    #[cfg(windows)]
    {
        Box::new(crate::windows_backend::WindowsBackend)
    }
    #[cfg(not(windows))]
    {
        Box::new(FakeBackend::default())
    }
}
