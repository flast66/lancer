"""Chargement de la base de commandes, des préférences utilisateur et des alias."""

from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

PACKAGE_DIR = Path(__file__).resolve().parent
BUILTIN_FILE = PACKAGE_DIR / "commands.json"
ALIAS_CATEGORY = "alias"
FUNCTION_CATEGORY = "fonctions"


@dataclass(frozen=True)
class Command:
    """Une entrée de la base de commandes."""

    name: str
    category: str
    description: str
    origin: str = "builtin"  # builtin | user | alias | function


@dataclass(frozen=True)
class Definition:
    """Un alias ou une fonction shell trouvé dans un fichier de configuration."""

    text: str
    source: str
    line: int


_ALIAS_RE = re.compile(r"^\s*alias\s+([A-Za-z_][\w-]*)\s*=\s*(.+?)\s*$")
_FUNCTION_RE = re.compile(
    r"^\s*(?:function\s+)?([A-Za-z_][\w-]*)\s*(?:\(\s*\))?\s*\{"
)

DEFAULT_SHELL_FILES = (
    "~/.bashrc",
    "~/.bash_aliases",
    "~/.zshrc",
    "~/.profile",
)


def normalize(text: str) -> str:
    """Minuscule et sans accents, pour une recherche tolérante."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def builtin_commands() -> list[Command]:
    """Lire la base fournie avec l'outil."""
    raw = json.loads(BUILTIN_FILE.read_text(encoding="utf-8"))
    return [
        Command(name=item["name"], category=category, description=item.get("description", ""))
        for category, items in raw.items()
        for item in items
    ]


def config_dir() -> Path:
    """Répertoire de configuration (XDG_CONFIG_HOME/cmdnav par défaut)."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "cmdnav"


def user_config_path() -> Path:
    return config_dir() / "commands.json"


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].replace("\\" + value[0], value[0])
    return value


def _commands_from_file(path: Path, origin: str) -> list[Command]:
    """Accepter un JSON (liste ou objet) ou un texte `catégorie|nom|description`."""
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".json" or text.lstrip().startswith(("[", "{")):
        raw = json.loads(text)
        items = raw.get("commands", []) if isinstance(raw, dict) else raw
        return [
            Command(
                name=str(item["name"]).strip(),
                category=str(item.get("category", "perso")).strip(),
                description=str(item.get("description", "")).strip(),
                origin=origin,
            )
            for item in items
            if isinstance(item, dict) and item.get("name")
        ]
    result = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|", 2)]
        if len(parts) < 2:
            continue
        while len(parts) < 3:
            parts.append("")
        result.append(
            Command(name=parts[1], category=parts[0] or "perso", description=parts[2], origin=origin)
        )
    return result


def load_user_commands(path: Path | None = None) -> tuple[list[Command], dict]:
    """Charger les commandes personnelles et les options associées.

    Retourne (commandes, options). Les options connues sont `include_aliases`
    et `shell_files`.
    """
    directory = config_dir()
    config_file = path or user_config_path()
    options: dict = {}
    commands: list[Command] = []

    if config_file.is_file():
        text = config_file.read_text(encoding="utf-8", errors="replace")
        if text.lstrip().startswith("{"):
            try:
                raw = json.loads(text)
            except json.JSONDecodeError:
                raw = {}
            options = {k: v for k, v in raw.items() if k in {"include_aliases", "shell_files"}}
            if isinstance(options.get("shell_files"), str):
                options["shell_files"] = [options["shell_files"]]
        commands.extend(_commands_from_file(config_file, "user"))

    txt_file = directory / "commands.txt"
    if txt_file != config_file:
        commands.extend(_commands_from_file(txt_file, "user"))
    return commands, options


def _shell_files(options: dict) -> list[Path]:
    configured = options.get("shell_files")
    names = configured if configured is not None else DEFAULT_SHELL_FILES
    files = [Path(str(name)).expanduser() for name in names]
    if configured is None:
        files.append(config_dir() / "shellrc")
        zdotdir = os.environ.get("ZDOTDIR")
        if zdotdir:
            files.append(Path(zdotdir).expanduser() / ".zshrc")
    return files


def shell_definitions(options: dict | None = None) -> tuple[dict[str, Definition], dict[str, Definition]]:
    """Extraire les alias et fonctions shell des fichiers de configuration."""
    options = options or {}
    aliases: dict[str, Definition] = {}
    functions: dict[str, Definition] = {}

    for path in _shell_files(options):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        index = 0
        while index < len(lines):
            line = lines[index]
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                index += 1
                continue

            match = _ALIAS_RE.match(line)
            if match:
                aliases.setdefault(
                    match.group(1),
                    Definition(_unquote(match.group(2)), str(path), index + 1),
                )
                index += 1
                continue

            match = _FUNCTION_RE.match(line)
            if match:
                block = [line]
                cursor = index + 1
                while cursor < len(lines) and cursor - index < 80:
                    block.append(lines[cursor])
                    if lines[cursor].strip().startswith("}"):
                        break
                    cursor += 1
                functions.setdefault(
                    match.group(1),
                    Definition("\n".join(block), str(path), index + 1),
                )
                index = cursor + 1
                continue
            index += 1
    return aliases, functions


def _shorten(text: str, length: int = 80) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else text[: length - 1] + "…"


def all_commands(
    config_path: Path | None = None,
    include_aliases: bool | None = None,
) -> tuple[list[Command], dict[str, Definition], dict[str, Definition]]:
    """Assembler base fournie, commandes perso, alias et fonctions.

    Une entrée personnelle portant le même nom qu'une commande fournie
    remplace cette dernière. Les alias ne sont ajoutés que s'ils ne
    duplicate pas une commande déjà présente.
    """
    extra, options = load_user_commands(config_path)
    show_aliases = options.get("include_aliases", True) if include_aliases is None else include_aliases
    aliases, functions = shell_definitions(options)

    by_name: dict[str, Command] = {}
    ordered_categories: list[str] = []
    for command in builtin_commands() + extra:
        key = normalize(command.name)
        if command.category not in ordered_categories:
            ordered_categories.append(command.category)
        if key:
            by_name[key] = command

    if show_aliases:
        for name, definition in aliases.items():
            key = normalize(name)
            if key and key not in by_name:
                ordered_categories.append(ALIAS_CATEGORY)
                by_name[key] = Command(
                    name=name,
                    category=ALIAS_CATEGORY,
                    description=_shorten(f"Alias : {definition.text}"),
                    origin="alias",
                )
        for name, definition in functions.items():
            key = normalize(name)
            if key and key not in by_name:
                ordered_categories.append(FUNCTION_CATEGORY)
                by_name[key] = Command(
                    name=name,
                    category=FUNCTION_CATEGORY,
                    description=_shorten(f"Fonction : {definition.text}", 80),
                    origin="function",
                )

    category_rank = {category: rank for rank, category in enumerate(dict.fromkeys(ordered_categories))}
    commands = sorted(
        by_name.values(),
        key=lambda command: (category_rank.get(command.category, 10_000), normalize(command.name)),
    )
    return commands, aliases, functions


def categories_of(commands: Iterable[Command]) -> list[str]:
    """Catégories distinctes, dans l'ordre d'affichage."""
    return list(dict.fromkeys(command.category for command in commands))
