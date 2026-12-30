"""Read the reference argparse tree without calling its catalog builder."""

import argparse
import json
from pathlib import Path

from app.commands.dispatch import build_parser
from app.commands.surface import command_list
from framework.project import read_identity


def inspect(parser):
    flags, controls, commands = {}, [], {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            assert not commands, "reassess multiple subparser groups"
            commands = action.choices
            continue
        assert isinstance(action, (argparse._HelpAction, argparse._StoreAction,
                                   argparse._StoreTrueAction)), "reassess parser action"
        assert action.nargs in (0, None) and action.help != argparse.SUPPRESS
        long, = [s[2:] for s in action.option_strings if s.startswith("--")]
        short = [s[1:] for s in action.option_strings if not s.startswith("--")]
        flag = dict(long=long, required=action.required, takes_value=action.nargs != 0)
        if short:
            flag["short"], = short
        if action.help:
            flag["description"] = action.help
        if action.choices:
            flag["possible_values"] = list(action.choices)
        if isinstance(action, argparse._HelpAction):
            controls.append(flag)
        else:
            assert long not in flags
            flags[long] = flag
    return flags, controls, commands


def reference(parser):
    root, controls, commands = inspect(parser)
    assert commands, "expected the reference commands"
    exits = [dict(path=[], flags=controls, commands=[])]
    children = []
    shared = root.copy()
    for name, child in commands.items():
        flags, controls, nested = inspect(child)
        assert not nested, "reassess nested reference commands"
        shared = {k: v for k, v in shared.items() if flags.get(k) == v}
        children.append(dict(name=name, description=child.description, flags=flags, commands=[]))
        exits.append(dict(path=[name], flags=controls, commands=[]))
    for child in children:
        child["flags"] = [flag for k, flag in child["flags"].items() if k not in shared]
    result = dict(name=parser.prog, description=parser.description, commands=children,
                  global_flags=list(shared.values()), parser_exits=exits)
    if local := [v for k, v in root.items() if k not in shared]:
        result["root_flags"] = local
    return result


tree = build_parser(read_identity(Path.cwd()).name, command_list())
print(json.dumps(reference(tree)))
