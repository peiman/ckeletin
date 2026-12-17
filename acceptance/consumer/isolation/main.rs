// This binary links the domain crate directly, without CLI dispatch.
use domain::{customers, ping};

fn main() {
    let result = ping::execute();
    assert_eq!(result.message, "demo is alive");
    assert_eq!(result.to_string(), "Pong! demo is alive");
    assert!(customers::valid_id("456"));
    assert!(!customers::valid_id("bad"));
    let records = customers::Records {
        valid: true,
        customers: vec!["456".into()],
    };
    assert_eq!(records.to_string(), "OK");
}
