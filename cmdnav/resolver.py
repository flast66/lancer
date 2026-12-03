"""Résolution d'une commande : emplacement, type, page man et source éventuelle."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .data import Command, Definition

SHELL_BUILTINS = {
    "alias", "bg", "bind", "break", "builtin", "caller", "cd", "command",
    "compgen", "complete", "continue", "declare", "dirs", "disown", "echo",
    "enable", "eval", "exec", "exit", "export", "false", "fc", "fg", "getopts",
    "hash", "help", "history", "jobs", "kill", "let", "local", "logout",
    "mapfile", "popd", "printf", "pushd", "pwd", "read", "readarray", "readonly",
    "return", "set", "shift", "shopt", "source", "suspend", "test", "times",
    "trap", "true", "type", "typeset", "ulimit", "umask", "unalias", "unset",
    "wait",
}

MAX_SOURCE_BYTES = 300_000


@dataclass
class Resolved:
    command: Command
    kind: str
    location: str
    source: str
    note: str
    man_page: bool


@lru_cache(maxsize=256)
def man_available(name: str) -> bool:
    """Vérifier l'existence d'une page de manuel (mise en cache)."""
    if shutil.which("man") is None:
        return False
    try:
        result = subprocess.run(
            ["man", "-w", name],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and bool(result.stdout.strip())


def _describe_binary(path: str) -> str:
    if shutil.which("file") is None:
        return "Fichier binaire (source indisponible)"
    try:
        result = subprocess.run(
            ["file", "-b", path],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
        )
        description = result.stdout.decode("utf-8", errors="replace").strip()
    except (OSError, subprocess.TimeoutExpired):
        description = ""
    return f"Binaire — {description}" if description else "Binaire (source indisponible)"


def _read_source(path: str) -> tuple[str, bool]:
    """Lire un script texte ; retourne (contenu, est_un_script)."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_SOURCE_BYTES)
    except OSError:
        return "", False
    if b"\x00" in raw[:4096]:
        return "", False
    try:
        return raw.decode("utf-8"), True
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace"), raw[:2] == b"#!"


def resolve(
    command: Command,
    aliases: dict[str, Definition] | None = None,
    functions: dict[str, Definition] | None = None,
    check_man: bool = True,
) -> Resolved:
    """Déterminer tout ce qu'il faut afficher pour une commande."""
    aliases = aliases or {}
    functions = functions or {}
    name = command.name
    man_page = man_available(name) if check_man else False

    definition = aliases.get(name)
    if definition is not None:
        source = (
            f"alias {name}={definition.text}\n"
            f"# Défini dans {definition.source}:{definition.line}"
        )
        return Resolved(command, "alias", f"{definition.source}:{definition.line}", source,
                        "Alias défini dans un fichier de configuration du shell", man_page)

    definition = functions.get(name)
    if definition is not None:
        return Resolved(command, "fonction", f"{definition.source}:{definition.line}",
                        definition.text, "Fonction shell locale", man_page)

    path = shutil.which(name)
    if path:
        source, is_script = _read_source(path)
        if is_script:
            return Resolved(command, "script", path, source, "Script lisible — source affichée", man_page)
        return Resolved(command, "binaire", path, "", _describe_binary(path), man_page)

    if name in SHELL_BUILTINS:
        return Resolved(command, "interne", "", "",
                        "Commande interne au shell (pas de fichier source)", man_page)

    return Resolved(command, "introuvable", "", "",
                    "Commande non trouvée dans le PATH ni dans les alias", man_page)
