//! Esc pressed twice within one second.

use std::time::{Duration, Instant};

pub const WINDOW: Duration = Duration::from_millis(1000);

#[derive(Debug, Default)]
pub struct EscEsc {
    pub(crate) last: Option<Instant>,
}

impl EscEsc {
    pub fn press(&mut self, now: Instant) -> bool {
        let fired = self
            .last
            .is_some_and(|last| now.duration_since(last) <= WINDOW);
        self.last = if fired { None } else { Some(now) };
        fired
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn double_press_fires() {
        let start = Instant::now();
        let mut k = EscEsc::default();
        assert!(!k.press(start));
        assert!(k.press(start + Duration::from_millis(400)));
    }

    #[test]
    fn slow_press_does_not_fire() {
        let start = Instant::now();
        let mut k = EscEsc::default();
        assert!(!k.press(start));
        assert!(!k.press(start + Duration::from_millis(1500)));
    }
}
