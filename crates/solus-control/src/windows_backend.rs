//! Windows desktop control: GDI capture, UI Automation, SendInput, window list.
//! Compiled only on Windows.

use crate::image_ops::{black_out, encode_png};
use crate::keys::{parse_chord, vk_for_key};
use crate::protocol::{Element, ScreenshotReply, WindowInfo};
use base64::Engine;
use std::mem::size_of;
use windows::Win32::Foundation::{BOOL, HWND, LPARAM, RECT, TRUE};
use windows::Win32::Graphics::Gdi::{
    BitBlt, CreateCompatibleBitmap, CreateCompatibleDC, DeleteDC, DeleteObject, GetDC, GetDIBits,
    ReleaseDC, SelectObject, BITMAPINFO, BITMAPINFOHEADER, BI_RGB, DIB_RGB_COLORS, HGDIOBJ, SRCCOPY,
};
use windows::Win32::System::Com::{
    CoCreateInstance, CoInitializeEx, CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED,
};
use windows::Win32::System::Threading::{AttachThreadInput, GetCurrentThreadId};
use windows::Win32::UI::Accessibility::{
    CUIAutomation, IUIAutomation, TreeScope_Descendants, UIA_ButtonControlTypeId,
    UIA_EditControlTypeId,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    SendInput, INPUT, INPUT_0, INPUT_KEYBOARD, INPUT_MOUSE, KEYBDINPUT, KEYEVENTF_KEYUP,
    KEYEVENTF_UNICODE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, MOUSEEVENTF_RIGHTDOWN,
    MOUSEEVENTF_RIGHTUP, MOUSEEVENTF_WHEEL, MOUSEINPUT, VIRTUAL_KEY, VK_CONTROL, VK_LWIN, VK_MENU,
    VK_SHIFT,
};
use windows::Win32::UI::WindowsAndMessaging::{
    EnumWindows, GetForegroundWindow, GetSystemMetrics, GetWindowTextW, GetWindowThreadProcessId,
    IsWindowVisible, SetCursorPos, SetForegroundWindow, ShowWindow, SM_CXSCREEN, SM_CYSCREEN,
    SW_RESTORE,
};

pub struct WindowsBackend;

fn ensure_com() -> Result<(), String> {
    // Initialise COM on the thread that will call UI Automation.
    let hr = unsafe { CoInitializeEx(None, COINIT_APARTMENTTHREADED) };
    if hr.is_ok() {
        return Ok(());
    }
    // Already initialised on this thread is fine.
    if hr.0 as u32 == 0x80010106 {
        return Ok(());
    }
    Err(format!("CoInitializeEx failed: {hr:?}"))
}

fn uia() -> Result<IUIAutomation, String> {
    ensure_com()?;
    unsafe {
        CoCreateInstance::<_, IUIAutomation>(&CUIAutomation, None, CLSCTX_INPROC_SERVER)
            .map_err(|e| format!("UIA init failed: {e}"))
    }
}

unsafe fn capture_rgb() -> Result<(i32, i32, Vec<u8>), String> {
    let width = GetSystemMetrics(SM_CXSCREEN);
    let height = GetSystemMetrics(SM_CYSCREEN);
    if width <= 0 || height <= 0 {
        return Err("screen size unavailable".into());
    }
    let hdc_screen = GetDC(HWND::default());
    if hdc_screen.is_invalid() {
        return Err("GetDC failed".into());
    }
    let hdc_mem = CreateCompatibleDC(hdc_screen);
    let hbmp = CreateCompatibleBitmap(hdc_screen, width, height);
    let old = SelectObject(hdc_mem, HGDIOBJ(hbmp.0));
    BitBlt(hdc_mem, 0, 0, width, height, hdc_screen, 0, 0, SRCCOPY)
        .map_err(|e| format!("BitBlt: {e}"))?;

    let mut info = BITMAPINFO {
        bmiHeader: BITMAPINFOHEADER {
            biSize: size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: width,
            biHeight: -height,
            biPlanes: 1,
            biBitCount: 32,
            biCompression: BI_RGB.0,
            ..Default::default()
        },
        ..Default::default()
    };
    let mut bgra = vec![0u8; (width * height * 4) as usize];
    let got = GetDIBits(
        hdc_mem,
        hbmp,
        0,
        height as u32,
        Some(bgra.as_mut_ptr() as *mut _),
        &mut info,
        DIB_RGB_COLORS,
    );
    SelectObject(hdc_mem, old);
    let _ = DeleteObject(HGDIOBJ(hbmp.0));
    let _ = DeleteDC(hdc_mem);
    ReleaseDC(HWND::default(), hdc_screen);
    if got == 0 {
        return Err("GetDIBits failed".into());
    }
    let mut rgb = vec![0u8; (width * height * 3) as usize];
    for i in 0..(width * height) as usize {
        rgb[i * 3] = bgra[i * 4 + 2];
        rgb[i * 3 + 1] = bgra[i * 4 + 1];
        rgb[i * 3 + 2] = bgra[i * 4];
    }
    Ok((width, height, rgb))
}

fn launch_target(name: &str) -> String {
    match name.trim().to_ascii_lowercase().as_str() {
        "notepad" => "notepad.exe".into(),
        "calculator" | "calc" => "calc.exe".into(),
        "explorer" | "file explorer" => "explorer.exe".into(),
        "paint" | "mspaint" => "mspaint.exe".into(),
        other => other.to_string(),
    }
}

fn role_name(id: i32) -> String {
    if id == UIA_EditControlTypeId.0 {
        "edit".into()
    } else if id == UIA_ButtonControlTypeId.0 {
        "button".into()
    } else {
        format!("control-{id}")
    }
}

fn elements() -> Result<Vec<Element>, String> {
    let uia = uia()?;
    let mut out = Vec::new();
    unsafe {
        let root = uia
            .GetRootElement()
            .map_err(|e| format!("UIA root failed: {e}"))?;
        let cond = uia
            .CreateTrueCondition()
            .map_err(|e| format!("UIA condition failed: {e}"))?;
        let found = root
            .FindAll(TreeScope_Descendants, &cond)
            .map_err(|e| format!("UIA search failed: {e}"))?;
        let len = found
            .Length()
            .map_err(|e| format!("UIA length failed: {e}"))?;
        for i in 0..len {
            let el = found
                .GetElement(i)
                .map_err(|e| format!("UIA element failed: {e}"))?;
            let secure = el
                .CurrentIsPassword()
                .map_err(|e| format!("password check failed: {e}"))?
                .as_bool();
            let name = el
                .CurrentName()
                .map(|b| b.to_string())
                .unwrap_or_default();
            let role_id = el.CurrentControlType().map(|c| c.0).unwrap_or(0);
            let rect = el.CurrentBoundingRectangle().unwrap_or(RECT::default());
            let w = (rect.right - rect.left).max(0);
            let h = (rect.bottom - rect.top).max(0);
            if w == 0 || h == 0 {
                continue;
            }
            if name.is_empty() && !secure {
                continue;
            }
            out.push(Element {
                name: if secure { "Password".into() } else { name },
                role: if secure {
                    "password".into()
                } else {
                    role_name(role_id)
                },
                x: rect.left,
                y: rect.top,
                w,
                h,
                secure,
            });
        }
    }
    Ok(out)
}

fn black_frame(width: i32, height: i32) -> Result<ScreenshotReply, String> {
    let rgb = vec![0u8; (width.max(1) * height.max(1) * 3) as usize];
    let png = encode_png(width.max(1) as u32, height.max(1) as u32, &rgb)?;
    Ok(ScreenshotReply {
        width: width.max(1),
        height: height.max(1),
        png_b64: base64::engine::general_purpose::STANDARD.encode(png),
        elements: Vec::new(),
        windows: Vec::new(),
    })
}

struct EnumState {
    windows: Vec<WindowInfo>,
    foreground: HWND,
}

unsafe extern "system" fn enum_proc(hwnd: HWND, lparam: LPARAM) -> BOOL {
    let state = &mut *(lparam.0 as *mut EnumState);
    if !IsWindowVisible(hwnd).as_bool() {
        return TRUE;
    }
    let mut buf = [0u16; 512];
    let n = GetWindowTextW(hwnd, &mut buf);
    if n == 0 {
        return TRUE;
    }
    let title = String::from_utf16_lossy(&buf[..n as usize]);
    let mut pid = 0u32;
    GetWindowThreadProcessId(hwnd, Some(&mut pid));
    state.windows.push(WindowInfo {
        title,
        pid,
        focused: hwnd == state.foreground,
    });
    TRUE
}

fn window_title(hwnd: HWND) -> String {
    let mut buf = [0u16; 512];
    let n = unsafe { GetWindowTextW(hwnd, &mut buf) };
    if n <= 0 {
        String::new()
    } else {
        String::from_utf16_lossy(&buf[..n as usize])
    }
}

fn foreground_title() -> String {
    window_title(unsafe { GetForegroundWindow() })
}

fn find_window(name: &str) -> Option<HWND> {
    let needle = name.to_lowercase();
    list_windows_win()
        .into_iter()
        .find(|w| w.title.to_lowercase().contains(&needle))
        .and_then(|_| {
            struct Find {
                needle: String,
                hwnd: HWND,
            }
            unsafe extern "system" fn find_proc(hwnd: HWND, lparam: LPARAM) -> BOOL {
                let state = &mut *(lparam.0 as *mut Find);
                let title = window_title(hwnd).to_lowercase();
                if !title.is_empty() && title.contains(&state.needle) {
                    state.hwnd = hwnd;
                    return BOOL(0);
                }
                TRUE
            }
            let mut find = Find {
                needle,
                hwnd: HWND::default(),
            };
            unsafe {
                let _ = EnumWindows(Some(find_proc), LPARAM(&mut find as *mut _ as isize));
            }
            if find.hwnd.0.is_null() {
                None
            } else {
                Some(find.hwnd)
            }
        })
}

fn focus_named(name: &str) -> Result<(), String> {
    let hwnd = find_window(name).ok_or_else(|| format!("no window matching {name}"))?;
    unsafe {
        let _ = ShowWindow(hwnd, SW_RESTORE);
        let foreground = GetForegroundWindow();
        let mut fg_pid = 0u32;
        let fg_thread = GetWindowThreadProcessId(foreground, Some(&mut fg_pid));
        let current = GetCurrentThreadId();
        if fg_thread != 0 && fg_thread != current {
            let _ = AttachThreadInput(current, fg_thread, true);
        }
        let _ = SetForegroundWindow(hwnd);
        if fg_thread != 0 && fg_thread != current {
            let _ = AttachThreadInput(current, fg_thread, false);
        }
    }
    for _ in 0..10 {
        let title = foreground_title();
        if title.to_lowercase().contains(&name.to_lowercase()) {
            return Ok(());
        }
        std::thread::sleep(std::time::Duration::from_millis(50));
    }
    Err(format!(
        "window {name} is not in the foreground (foreground is {})",
        foreground_title()
    ))
}

fn list_windows_win() -> Vec<WindowInfo> {
    let mut state = EnumState {
        windows: Vec::new(),
        foreground: unsafe { GetForegroundWindow() },
    };
    unsafe {
        let _ = EnumWindows(Some(enum_proc), LPARAM(&mut state as *mut _ as isize));
    }
    state.windows
}

fn send_mouse(flags: windows::Win32::UI::Input::KeyboardAndMouse::MOUSE_EVENT_FLAGS, data: u32) {
    let input = INPUT {
        r#type: INPUT_MOUSE,
        Anonymous: INPUT_0 {
            mi: MOUSEINPUT {
                dx: 0,
                dy: 0,
                mouseData: data,
                dwFlags: flags,
                time: 0,
                dwExtraInfo: 0,
            },
        },
    };
    unsafe {
        SendInput(&[input], size_of::<INPUT>() as i32);
    }
}

fn send_vk(vk: u16, up: bool) {
    let input = INPUT {
        r#type: INPUT_KEYBOARD,
        Anonymous: INPUT_0 {
            ki: KEYBDINPUT {
                wVk: VIRTUAL_KEY(vk),
                wScan: 0,
                dwFlags: if up { KEYEVENTF_KEYUP } else { Default::default() },
                time: 0,
                dwExtraInfo: 0,
            },
        },
    };
    unsafe {
        SendInput(&[input], size_of::<INPUT>() as i32);
    }
}

fn send_unicode(ch: u16, up: bool) {
    let mut flags = KEYEVENTF_UNICODE;
    if up {
        flags |= KEYEVENTF_KEYUP;
    }
    let input = INPUT {
        r#type: INPUT_KEYBOARD,
        Anonymous: INPUT_0 {
            ki: KEYBDINPUT {
                wVk: VIRTUAL_KEY(0),
                wScan: ch,
                dwFlags: flags,
                time: 0,
                dwExtraInfo: 0,
            },
        },
    };
    unsafe {
        SendInput(&[input], size_of::<INPUT>() as i32);
    }
}

impl crate::backend::Backend for WindowsBackend {
    fn screenshot(&mut self) -> Result<ScreenshotReply, String> {
        let (width, height, mut rgb) = unsafe { capture_rgb()? };
        let elements = match elements() {
            Ok(elements) => elements,
            Err(_) => return black_frame(width, height),
        };
        black_out(&mut rgb, width, height, &elements);
        let png = encode_png(width as u32, height as u32, &rgb)?;
        Ok(ScreenshotReply {
            width,
            height,
            png_b64: base64::engine::general_purpose::STANDARD.encode(png),
            elements,
            windows: list_windows_win(),
        })
    }

    fn click(&mut self, x: i32, y: i32, button: &str) -> Result<(), String> {
        unsafe {
            SetCursorPos(x, y).map_err(|e| e.to_string())?;
        }
        if button.eq_ignore_ascii_case("right") {
            send_mouse(MOUSEEVENTF_RIGHTDOWN, 0);
            send_mouse(MOUSEEVENTF_RIGHTUP, 0);
        } else {
            send_mouse(MOUSEEVENTF_LEFTDOWN, 0);
            send_mouse(MOUSEEVENTF_LEFTUP, 0);
        }
        Ok(())
    }

    fn type_text(&mut self, text: &str) -> Result<(), String> {
        for ch in text.encode_utf16() {
            send_unicode(ch, false);
            send_unicode(ch, true);
        }
        Ok(())
    }

    fn hotkey(&mut self, keys: &str) -> Result<(), String> {
        let chord = parse_chord(keys)?;
        let vk = vk_for_key(&chord.key).ok_or_else(|| format!("unknown key {}", chord.key))?;
        if chord.ctrl {
            send_vk(VK_CONTROL.0, false);
        }
        if chord.alt {
            send_vk(VK_MENU.0, false);
        }
        if chord.shift {
            send_vk(VK_SHIFT.0, false);
        }
        if chord.win {
            send_vk(VK_LWIN.0, false);
        }
        send_vk(vk, false);
        send_vk(vk, true);
        if chord.win {
            send_vk(VK_LWIN.0, true);
        }
        if chord.shift {
            send_vk(VK_SHIFT.0, true);
        }
        if chord.alt {
            send_vk(VK_MENU.0, true);
        }
        if chord.ctrl {
            send_vk(VK_CONTROL.0, true);
        }
        Ok(())
    }

    fn scroll(&mut self, direction: &str, amount: i32) -> Result<(), String> {
        let notches = amount.max(1);
        let delta = if direction.eq_ignore_ascii_case("up") {
            120 * notches
        } else {
            -120 * notches
        };
        send_mouse(MOUSEEVENTF_WHEEL, delta as u32);
        Ok(())
    }

    fn open_app(&mut self, name: &str) -> Result<(), String> {
        if !crate::server::safe_app_name(name) {
            return Err("app name rejected".into());
        }
        let target = launch_target(name);
        let wide: Vec<u16> = target.encode_utf16().chain(std::iter::once(0)).collect();
        let result = unsafe {
            windows::Win32::UI::Shell::ShellExecuteW(
                HWND::default(),
                windows::core::w!("open"),
                windows::core::PCWSTR(wide.as_ptr()),
                windows::core::PCWSTR::null(),
                windows::core::PCWSTR::null(),
                windows::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL,
            )
        };
        if result.0 as isize <= 32 {
            return Err(format!("ShellExecuteW failed for {name}"));
        }
        self.wait_for_window(name, 5.0)
    }

    fn focus_window(&mut self, name: &str) -> Result<(), String> {
        focus_named(name)
    }

    fn wait_for_window(&mut self, name: &str, timeout_s: f32) -> Result<(), String> {
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs_f32(timeout_s.max(0.5));
        let mut last = format!("window did not appear: {name}");
        while std::time::Instant::now() < deadline {
            match focus_named(name) {
                Ok(()) => return Ok(()),
                Err(err) => last = err,
            }
            std::thread::sleep(std::time::Duration::from_millis(150));
        }
        Err(last)
    }

    fn foreground_title(&mut self) -> Result<String, String> {
        Ok(foreground_title())
    }

    fn list_windows(&mut self) -> Result<Vec<WindowInfo>, String> {
        Ok(list_windows_win())
    }
}
