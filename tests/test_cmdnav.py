"""Tests unitaires des couches données, résolution et mise en page."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cmdnav import resolver
from cmdnav.data import (
    Command,
    all_commands,
    categories_of,
    load_user_commands,
    normalize,
    shell_definitions,
)
from cmdnav.ui import App, compute_layout


class FakeScreen:
    """Minimal screen stub for testing App state without curses."""

    def getmaxyx(self):
        return (30, 120)


class DataTests(unittest.TestCase):
    def test_normalize_ignores_accents_and_case(self):
        self.assertEqual(normalize("Réseau"), normalize("reseau"))
        self.assertEqual(normalize("DÉVELOPPEMENT"), "developpement")

    def test_builtins_are_grouped_and_sorted(self):
        commands, aliases, functions = all_commands(include_aliases=False)
        self.assertGreater(len(commands), 150)
        self.assertIn("fichiers", categories_of(commands))
        self.assertIn("paquets", categories_of(commands))
        positions = {command.name: index for index, command in enumerate(commands)}
        self.assertLess(positions["ls"], positions["awk"])
        self.assertEqual([c.name for c in commands if c.category == "fichiers"][:2], ["basename", "cd"])

    def test_user_json_overrides_builtin_and_txt_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cmdnav"
            root.mkdir()
            config = root / "commands.json"
            config.write_text(
                '{"commands": [{"category": "perso", "name": "ls", '
                '"description": "Ma liste"}]}',
                encoding="utf-8",
            )
            (root / "commands.txt").write_text("perso|backup|Sauvegarde\n", encoding="utf-8")
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
                extra, options = load_user_commands(config)
                commands, _, _ = all_commands(config_path=config, include_aliases=False)
        self.assertEqual(len(extra), 2)  # commands.json + commands.txt
        self.assertEqual(options, {})
        named = {command.name: command for command in commands}
        self.assertEqual(named["ls"].category, "perso")
        self.assertEqual(named["ls"].description, "Ma liste")
        self.assertEqual(named["backup"].description, "Sauvegarde")

    def test_aliases_and_functions_are_parsed(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc = Path(tmp) / "shellrc"
            rc.write_text(
                "# commentaire\n"
                "alias ll='ls -la'\n"
                'alias gs="git status"\n'
                "mafonction() {\n"
                "  echo bonjour\n"
                "}\n",
                encoding="utf-8",
            )
            aliases, functions = shell_definitions({"shell_files": [str(rc)]})
        self.assertEqual(aliases["ll"].text, "ls -la")
        self.assertEqual(aliases["gs"].text, "git status")
        self.assertIn("echo bonjour", functions["mafonction"].text)

    def test_alias_is_added_only_when_name_is_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc = Path(tmp) / "shellrc"
            rc.write_text("alias ls='ls --color=auto'\nalias ll='ls -l'\n", encoding="utf-8")
            config = Path(tmp) / "commands.json"
            config.write_text(
                '{"commands": [], "shell_files": ["' + str(rc) + '"]}', encoding="utf-8"
            )
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
                commands, aliases, _ = all_commands(config_path=config, include_aliases=True)
        self.assertEqual(aliases["ls"].text, "ls --color=auto")
        names = {command.name for command in commands}
        self.assertIn("ll", names)
        self.assertEqual(next(c for c in commands if c.name == "ll").category, "alias")
        self.assertNotIn("ls", [c.name for c in commands if c.origin == "alias"])


class ResolverTests(unittest.TestCase):
    def test_builtin_without_path(self):
        command = Command("cd", "fichiers", "Changer de répertoire")
        with patch.object(resolver.shutil, "which", return_value=None):
            result = resolver.resolve(command, check_man=False)
        self.assertEqual(result.kind, "interne")
        self.assertEqual(result.source, "")

    def test_alias_source(self):
        from cmdnav.data import Definition

        command = Command("ll", "alias", "Alias")
        definition = Definition("ls -la", "/tmp/shellrc", 3)
        result = resolver.resolve(command, {"ll": definition}, check_man=False)
        self.assertEqual(result.kind, "alias")
        self.assertIn("alias ll=ls -la", result.source)
        self.assertIn("/tmp/shellrc:3", result.location)

    def test_script_source_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "monscript"
            script.write_text("#!/bin/sh\necho coucou\n", encoding="utf-8")
            script.chmod(0o755)
            with patch.dict(os.environ, {"PATH": tmp + os.pathsep + os.environ.get("PATH", "")}):
                command = Command("monscript", "perso", "Script perso")
                result = resolver.resolve(command, check_man=False)
        self.assertEqual(result.kind, "script")
        self.assertIn("echo coucou", result.source)

    def test_missing_man_is_handled(self):
        with patch.object(resolver.shutil, "which", return_value=None):
            self.assertFalse(resolver.man_available("ls"))
        resolver.man_available.cache_clear()


class UiStateTests(unittest.TestCase):
    def setUp(self):
        commands, aliases, functions = all_commands(include_aliases=False)
        self.app = App(FakeScreen(), commands, aliases, functions)

    def test_filter_ignores_accents(self):
        self.app.apply_filter("reseau")
        self.assertGreater(len(self.app.filtered), 0)
        self.assertTrue(all(c.category == "réseau" for c in self.app.filtered))

    def test_filter_matches_description(self):
        self.app.apply_filter("copier")
        self.assertIn("cp", [c.name for c in self.app.filtered])
        self.assertIn("scp", [c.name for c in self.app.filtered])

    def test_category_navigation(self):
        self.app.apply_filter("")
        self.app.goto_category(1)
        self.assertEqual(self.app.current().name, "awk")
        self.app.goto_category(-1)
        self.assertEqual(self.app.current().name, "basename")


class LayoutTests(unittest.TestCase):
    def test_three_panes_on_wide_terminal(self):
        layout = compute_layout(120, 30)
        self.assertGreater(layout.w_cat, 0)
        self.assertGreater(layout.w_cmd, 0)
        self.assertGreater(layout.w_prev, 0)
        self.assertEqual(layout.x_prev + layout.w_prev, 120)

    def test_single_pane_on_narrow_terminal(self):
        layout = compute_layout(60, 20)
        self.assertEqual(layout.w_prev, 0)
        self.assertEqual(layout.w_cmd, 60)


if __name__ == "__main__":
    unittest.main()
