//! Hotkey parsing. OS-neutral and unit tested.

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Chord {
    pub ctrl: bool,
    pub alt: bool,
    pub shift: bool,
    pub win: bool,
    pub key: String,
}

pub fn parse_chord(raw: &str) -> Result<Chord, String> {
    let mut chord = Chord {
        ctrl: false,
        alt: false,
        shift: false,
        win: false,
        key: String::new(),
    };
    let parts: Vec<&str> = raw.split('+').map(str::trim).filter(|p| !p.is_empty()).collect();
    if parts.is_empty() {
        return Err("empty hotkey".into());
    }
    for (i, part) in parts.iter().enumerate() {
        let p = part.to_ascii_lowercase();
        let last = i == parts.len() - 1;
        match p.as_str() {
            "ctrl" | "control" if !last => chord.ctrl = true,
            "alt" if !last => chord.alt = true,
            "shift" if !last => chord.shift = true,
            "win" | "windows" | "meta" if !last => chord.win = true,
            _ if last => chord.key = p,
            other => return Err(format!("unknown modifier {other}")),
        }
    }
    if chord.key.is_empty() {
        return Err("hotkey missing key".into());
    }
    Ok(chord)
}

/// Virtual-key code for a named key. Letters and digits map directly.
pub fn vk_for_key(key: &str) -> Option<u16> {
    let k = key.to_ascii_lowercase();
    if k.len() == 1 {
        let c = k.chars().next().unwrap();
        if c.is_ascii_alphanumeric() {
            return Some(c.to_ascii_uppercase() as u16);
        }
    }
    Some(match k.as_str() {
        "enter" | "return" => 0x0D,
        "tab" => 0x09,
        "escape" | "esc" => 0x1B,
        "space" => 0x20,
        "backspace" => 0x08,
        "delete" | "del" => 0x2E,
        "up" => 0x26,
        "down" => 0x28,
        "left" => 0x25,
        "right" => 0x27,
        "home" => 0x24,
        "end" => 0x23,
        "f1" => 0x70,
        "f2" => 0x71,
        "f3" => 0x72,
        "f4" => 0x73,
        "f5" => 0x74,
        "f6" => 0x75,
        "f7" => 0x76,
        "f8" => 0x77,
        "f9" => 0x78,
        "f10" => 0x79,
        "f11" => 0x7A,
        "f12" => 0x7B,
        _ => return None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_ctrl_c() {
        let c = parse_chord("ctrl+c").unwrap();
        assert!(c.ctrl);
        assert_eq!(c.key, "c");
        assert_eq!(vk_for_key("c"), Some(b'C' as u16));
    }

    #[test]
    fn parses_alt_f4() {
        let c = parse_chord("alt+f4").unwrap();
        assert!(c.alt);
        assert_eq!(vk_for_key("f4"), Some(0x73));
    }
}
