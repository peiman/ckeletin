use crate::root::Commands;
use domain::customers::{Records, valid_id};
use infrastructure::output::{ExitError, Output};
use std::fs::{OpenOptions, read_to_string};
use std::io::Write;

#[derive(clap::Subcommand, Debug)]
pub enum Customer {
    Add { id: String },
    List,
    Validate { id: String },
}

#[derive(clap::Subcommand, Debug)]
pub enum Invoice {
    Validate { id: String },
}

pub fn execute(output: &Output, command: &Commands) -> Result<(), ExitError> {
    let path = "customers.txt";
    let mut customers = Vec::new();
    match command {
        Commands::Customer(Customer::List) => {
            customers = read_to_string(path)?.lines().map(str::to_owned).collect();
        }
        Commands::Customer(Customer::Add { id } | Customer::Validate { id })
        | Commands::Invoice(Invoice::Validate { id }) => {
            if !valid_id(id) {
                return Err(ExitError::new("expected a numeric ID", 42));
            }
            if matches!(command, Commands::Customer(Customer::Add { .. })) {
                let mut file = OpenOptions::new().append(true).create(true).open(path)?;
                writeln!(file, "{id}")?;
            }
        }
        _ => unreachable!("only record commands are routed here"),
    }
    output.success_stdout(
        &crate::subcommand_name(command),
        &Records {
            valid: true,
            customers,
        },
    )?;
    Ok(())
}
