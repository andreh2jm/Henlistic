//! Solus desktop control layer.
//!
//! Windows: GDI screenshots, UI Automation (password fields flagged and
//! blacked out), SendInput, window list/focus. Other platforms: a fake
//! backend so the protocol and tests still run.

pub mod backend;
pub mod image_ops;
pub mod keys;
pub mod killswitch;
pub mod protocol;
pub mod redact;
pub mod server;

#[cfg(windows)]
pub mod windows_backend;
#[cfg(windows)]
pub mod hook;
