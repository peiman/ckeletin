use infrastructure::output::{Output, OutputMode};
use std::io::{self, Write};

struct Failing;

impl Write for Failing {
    fn write(&mut self, _: &[u8]) -> io::Result<usize> {
        Err(io::Error::other("writer denied"))
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

fn main() -> io::Result<()> {
    let output = Output::new(OutputMode::Json);
    let mut first = Vec::new();
    let mut second = Vec::new();
    output.success("probe", &"first", &mut first)?;
    if first.is_empty() {
        eprintln!("TEST-003 writer bypassed");
        std::process::exit(42);
    }
    let failure = output.success("probe", &"first", &mut Failing).unwrap_err();
    assert_eq!(failure.to_string(), "writer denied");
    output.success("probe", &"second", &mut second)?;
    println!(
        "[{},{}]",
        String::from_utf8(first).unwrap(),
        String::from_utf8(second).unwrap()
    );
    Ok(())
}
