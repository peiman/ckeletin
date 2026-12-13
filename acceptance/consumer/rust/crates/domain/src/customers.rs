use std::fmt;

#[derive(serde::Serialize)]
pub struct Records {
    pub valid: bool,
    pub customers: Vec<String>,
}

impl fmt::Display for Records {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(out, "OK")
    }
}

pub fn valid_id(id: &str) -> bool {
    !id.is_empty() && id.bytes().all(|c| c.is_ascii_digit())
}
