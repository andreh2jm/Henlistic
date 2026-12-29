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

#[cfg(test)]
mod server_tests {
    use crate::server::{safe_app_name, tokens_equal};

    #[test]
    fn token_compare_rejects_mismatch() {
        assert!(tokens_equal("abc", "abc"));
        assert!(!tokens_equal("abc", "abd"));
        assert!(!tokens_equal("abc", "ab"));
    }

    #[test]
    fn app_name_rejects_metacharacters() {
        assert!(safe_app_name("Notepad"));
        assert!(!safe_app_name("notepad&calc"));
        assert!(!safe_app_name("notepad|more"));
    }
}

#[cfg(windows)]
pub mod windows_backend;
#[cfg(windows)]
pub mod hook;
