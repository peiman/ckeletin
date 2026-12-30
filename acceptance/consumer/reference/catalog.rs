// Read the actual Rust definitions without linking the catalog adapter or
// relying on its test helpers. Built clap also knows the generated help tree.
mod root {
    include!(env!("PARSER_RS"));
}
use clap::{ArgAction, Command, CommandFactory};
use serde_json::{Value, json};

fn inspect(command: &Command) -> Value {
    assert!(
        !command.is_hide_set() && !command.is_allow_external_subcommands_set(),
        "reassess visibility and runtime commands"
    );
    let args: Vec<_> = command.get_arguments().map(|arg| {
        assert!(!arg.is_hide_set() && !arg.is_positional() && arg.get_long().is_some(),
                "reassess the reference parser shape");
        json!({
            "long": arg.get_long(),
            "short": arg.get_short(),
            "global": arg.is_global_set(),
            "exit": matches!(arg.get_action(), ArgAction::Help | ArgAction::HelpShort |
                             ArgAction::HelpLong | ArgAction::Version),
            "required": arg.is_required_set(),
            "takes_value": arg.get_action().takes_values(),
            "aliases": arg.get_visible_aliases().unwrap_or_default(),
            "possible_values": arg.get_possible_values().iter().map(|v| v.get_name()).collect::<Vec<_>>(),
            "description": arg.get_help().map(ToString::to_string),
        })
    }).collect();
    json!({
        "name":command.get_name(),
        "description":command.get_about().map(ToString::to_string).unwrap_or_default(),
        "args":args,
        "commands":command.get_subcommands().map(inspect).collect::<Vec<_>>()
    })
}

fn main() {
    let raw = root::Cli::command();
    assert!(
        raw.find_subcommand("help").is_none(),
        "review declared help before classifying it"
    );
    let mut command = raw.version(std::env::args().nth(1).unwrap());
    command.build();
    println!("{}", inspect(&command));
}
