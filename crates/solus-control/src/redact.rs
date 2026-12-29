//! Never log typed text. Control-layer logs keep length only.

pub fn typed_log(text: &str) -> String {
    format!("[typed {} chars]", text.chars().count())
}

pub fn redact_request_for_log(op: &str, text: &str) -> String {
    if op == "type" {
        format!("op=type {}", typed_log(text))
    } else {
        format!("op={op}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn type_log_hides_payload() {
        let line = redact_request_for_log("type", "super-secret-password");
        assert!(!line.contains("super-secret-password"));
        assert!(line.contains("typed 21 chars"));
    }
}
