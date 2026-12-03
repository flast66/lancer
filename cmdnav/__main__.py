"""Point d'entrée de cmdnav."""

from __future__ import annotations

import argparse
import locale
from pathlib import Path

from . import __version__
from .data import all_commands


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cmdnav",
        description="Explorer les commandes du système dans une interface ncurses.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="afficher la base de commandes au format catégorie<TAB>commande<TAB>description",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="fichier de commandes personnelles à utiliser (par défaut ~/.config/cmdnav/commands.json)",
    )
    parser.add_argument(
        "--no-aliases",
        action="store_true",
        help="ne pas détecter les alias et fonctions shell",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass

    commands, aliases, functions = all_commands(
        config_path=args.config,
        include_aliases=False if args.no_aliases else None,
    )

    if args.list:
        for command in commands:
            print(f"{command.category}\t{command.name}\t{command.description}")
        return 0

    from .ui import run

    run(commands, aliases, functions)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
