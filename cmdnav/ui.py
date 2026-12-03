"""Interface ncurses inspirée de ranger : catégories, commandes et aperçu."""

from __future__ import annotations

import curses
import shutil
import subprocess
from dataclasses import dataclass

from . import resolver
from .data import Command, Definition, categories_of, normalize

TITLE = 1
CATEGORY = 2
DIM = 3
GOOD = 4
BAD = 5

HELP_LINES = [
    "cmdnav — explorateur de commandes en terminal",
    "",
    "Déplacement",
    "  j / ↓       commande suivante",
    "  k / ↑       commande précédente",
    "  h / ←       début de la catégorie courante, puis catégorie précédente",
    "  l / →       catégorie suivante",
    "  g / Home    première commande",
    "  G / End     dernière commande",
    "  PgUp/PgDn   page précédente / suivante",
    "",
    "Recherche",
    "  /           filtrer (nom, catégorie, description ; accents ignorés)",
    "  Entrée      valider le filtre",
    "  Échap       annuler le filtre",
    "  c           effacer le filtre",
    "",
    "Actions sur la commande sélectionnée",
    "  Entrée / m  page man complète (man <commande>)",
    "  s           source de la commande (script, alias ou fonction locale)",
    "  p / v       ouvrir l'aperçu en plein écran",
    "",
    "Général",
    "  ?           cette aide",
    "  q / Échap   quitter",
    "",
    "Personnalisation : ~/.config/cmdnav/commands.json ou commands.txt",
    "Les alias et fonctions des fichiers shell sont détectés automatiquement.",
]


@dataclass
class Layout:
    width: int
    height: int
    x_cat: int = 0
    w_cat: int = 0
    x_cmd: int = 0
    w_cmd: int = 0
    x_prev: int = 0
    w_prev: int = 0

    @property
    def list_top(self) -> int:
        return 2

    @property
    def list_height(self) -> int:
        return max(1, self.height - 3)


def compute_layout(width: int, height: int) -> Layout:
    if width >= 100:
        w_cat = min(24, max(16, width // 6))
        w_prev = min(54, max(30, width // 3))
        w_cmd = max(20, width - w_cat - w_prev - 2)
        return Layout(width, height, 0, w_cat, w_cat + 1, w_cmd, w_cat + w_cmd + 2, w_prev)
    if width >= 66:
        w_cmd = max(24, width - 32)
        return Layout(width, height, 0, 0, 0, w_cmd, w_cmd + 1, width - w_cmd - 1)
    return Layout(width, height, 0, 0, 0, width, 0, 0)


def put(win, y: int, x: int, text: str, attr: int = 0, width: int | None = None) -> None:
    """Écrire une ligne en la coupant proprement aux bords de la fenêtre."""
    height, win_width = win.getmaxyx()
    if y < 0 or y >= height or x < 0 or x >= win_width:
        return
    available = win_width - x
    if width is not None:
        available = min(available, width)
    if available <= 0:
        return
    try:
        win.addnstr(y, x, text, available, attr)
    except curses.error:
        pass


def init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(TITLE, curses.COLOR_CYAN, -1)
    curses.init_pair(CATEGORY, curses.COLOR_YELLOW, -1)
    curses.init_pair(DIM, curses.COLOR_BLACK, -1)
    curses.init_pair(GOOD, curses.COLOR_GREEN, -1)
    curses.init_pair(BAD, curses.COLOR_RED, -1)


def style(which: int) -> int:
    return curses.color_pair(which)


class App:
    def __init__(
        self,
        stdscr,
        commands: list[Command],
        aliases: dict[str, Definition],
        functions: dict[str, Definition],
    ) -> None:
        self.stdscr = stdscr
        self.commands = commands
        self.aliases = aliases
        self.functions = functions
        self.filtered = commands[:]
        self.index = 0
        self.top = 0
        self.query = ""
        self.draft = ""
        self.searching = False
        self.message = ""
        self.cache: dict[str, resolver.Resolved] = {}
        self.layout = compute_layout(*stdscr.getmaxyx())

    # ---------- état ----------

    def current(self) -> Command | None:
        if not self.filtered:
            return None
        return self.filtered[min(self.index, len(self.filtered) - 1)]

    def resolved(self) -> resolver.Resolved | None:
        command = self.current()
        if command is None:
            return None
        if command.name not in self.cache:
            self.cache[command.name] = resolver.resolve(command, self.aliases, self.functions)
        return self.cache[command.name]

    def apply_filter(self, query: str) -> None:
        self.query = query
        tokens = normalize(query).split()
        if tokens:
            self.filtered = [
                command
                for command in self.commands
                if all(
                    token in normalize(command.name + " " + command.category + " " + command.description)
                    for token in tokens
                )
            ]
        else:
            self.filtered = self.commands[:]
        self.index = min(self.index, max(0, len(self.filtered) - 1))
        self.top = 0
        self.ensure_visible()

    def ensure_visible(self) -> None:
        height = self.layout.list_height
        if self.index < self.top:
            self.top = self.index
        elif self.index >= self.top + height:
            self.top = self.index - height + 1
        self.top = max(0, self.top)

    def move(self, delta: int) -> None:
        if not self.filtered:
            return
        self.index = max(0, min(len(self.filtered) - 1, self.index + delta))
        self.ensure_visible()

    def category_indices(self) -> list[int]:
        indices: list[int] = []
        for position, command in enumerate(self.filtered):
            if not indices or self.filtered[indices[-1]].category != command.category:
                indices.append(position)
        return indices

    def goto_category(self, direction: int) -> None:
        starts = self.category_indices()
        if not starts:
            return
        here = max(i for i, start in enumerate(starts) if start <= self.index)
        if direction < 0 and self.index > starts[here]:
            target = starts[here]
        else:
            target = starts[max(0, min(len(starts) - 1, here + direction))]
        self.index = target
        self.ensure_visible()

    # ---------- rendu ----------

    def run(self) -> None:
        curses.curs_set(0)
        self.stdscr.nodelay(False)
        while True:
            self.draw()
            key = self.stdscr.getch()
            self.message = ""
            if key == curses.KEY_RESIZE:
                self.layout = compute_layout(*self.stdscr.getmaxyx())
                self.ensure_visible()
                continue
            if not self.handle(key):
                return

    def draw(self) -> None:
        std = self.stdscr
        std.erase()
        height, width = std.getmaxyx()
        layout = compute_layout(width, height)
        self.layout = layout
        title = " cmdnav "
        count = f"{len(self.filtered)}/{len(self.commands)} commandes"
        put(std, 0, 0, title, style(TITLE) | curses.A_BOLD)
        put(std, 0, len(title) + 1, count, style(DIM))
        if self.query:
            put(std, 0, len(title) + len(count) + 2, f" / {self.query}", style(GOOD))
        if height < 6 or width < 20:
            put(std, 1, 0, "Terminal trop petit", style(BAD))
            self.draw_bottom(layout)
            std.refresh()
            return

        if layout.w_cat:
            self.draw_categories(layout)
        self.draw_commands(layout)
        if layout.w_prev:
            self.draw_preview(layout)
        self.draw_bottom(layout)
        std.refresh()

    def draw_categories(self, layout: Layout) -> None:
        std = self.stdscr
        put(std, layout.list_top - 1, layout.x_cat, " CATÉGORIES", style(TITLE) | curses.A_BOLD)
        categories = categories_of(self.filtered)
        active = self.current().category if self.current() else None
        counts: dict[str, int] = {}
        for command in self.filtered:
            counts[command.category] = counts.get(command.category, 0) + 1
        for row, category in enumerate(categories[: layout.list_height]):
            y = layout.list_top + row
            attr = curses.A_REVERSE if category == active else style(CATEGORY)
            put(std, y, layout.x_cat, " " + category, attr, layout.w_cat - 4)
            put(std, y, layout.x_cat + layout.w_cat - 4, f"{counts[category]:>3}", style(DIM))

    def draw_commands(self, layout: Layout) -> None:
        std = self.stdscr
        cat_width = min(15, max(9, layout.w_cmd // 4))
        name_width = min(18, max(11, layout.w_cmd // 3))
        header = f" {'CATÉGORIE':<{cat_width - 1}}{'COMMANDE':<{name_width - 1}}DESCRIPTION"
        put(std, layout.list_top - 1, layout.x_cmd, header, style(TITLE) | curses.A_BOLD,
            layout.w_cmd)

        for row in range(layout.list_height):
            position = self.top + row
            if position >= len(self.filtered):
                break
            command = self.filtered[position]
            attr = curses.A_REVERSE if position == self.index else 0
            y = layout.list_top + row
            put(std, y, layout.x_cmd, " " + command.category, attr | style(CATEGORY), cat_width)
            put(std, y, layout.x_cmd + cat_width, command.name, attr | curses.A_BOLD, name_width)
            put(std, y, layout.x_cmd + cat_width + name_width, command.description, attr,
                layout.w_cmd - cat_width - name_width)

    def preview_content(self, max_source: int | None = None) -> list[tuple[str, int]]:
        result = self.resolved()
        if result is None:
            return [("Aucune commande sélectionnée", style(DIM))]
        command = result.command
        fields = [
            (f" {'Commande':<12}{command.name}", style(TITLE) | curses.A_BOLD),
            (f" {'Catégorie':<12}{command.category}", style(CATEGORY)),
            (f" {'Description':<12}{command.description}", 0),
            (f" {'Type':<12}{result.kind}", style(GOOD) if result.kind != "introuvable" else style(BAD)),
            (f" {'Emplacement':<12}{result.location or '—'}", 0),
            (
                f" {'Page man':<12}"
                + ("disponible — Entrée pour lire" if result.man_page else "absente"),
                style(GOOD) if result.man_page else style(DIM),
            ),
            (f" {'Détail':<12}{result.note}", style(DIM)),
        ]
        fields.append(("", 0))
        if result.source:
            fields.append((" Source (extrait)" if max_source else " Source", style(TITLE) | curses.A_BOLD))
            lines = result.source.splitlines()
            for number, line in enumerate(lines if max_source is None else lines[:max_source], 1):
                fields.append((f" {number:>4} │ {line}", 0))
        else:
            fields.append((" Source", style(TITLE) | curses.A_BOLD))
            fields.append(("  Aucune source exploitable pour cette commande.", style(DIM)))
            fields.append(("  Appuyez sur s pour plus de détails.", style(DIM)))
        return fields

    def draw_preview(self, layout: Layout) -> None:
        std = self.stdscr
        put(std, layout.list_top - 1, layout.x_prev, " APERÇU", style(TITLE) | curses.A_BOLD)
        content = self.preview_content(max_source=layout.list_height - 9)
        for row, (text, attr) in enumerate(content[: layout.list_height]):
            put(std, layout.list_top + row, layout.x_prev, text, attr, layout.w_prev)

    def draw_bottom(self, layout: Layout) -> None:
        std = self.stdscr
        y = layout.height - 1
        if self.searching:
            text = f" Recherche : {self.draft}"
            put(std, y, 0, text, style(GOOD) | curses.A_BOLD, layout.width)
            return
        if self.message:
            put(std, y, 0, " " + self.message, style(GOOD), layout.width)
            return
        help_text = (
            " j/k naviguer | h/l catégories | / filtrer | c effacer "
            "| ⏎ man | s source | p aperçu | ? aide | q quitter"
        )
        put(std, y, 0, help_text, style(DIM), layout.width)

    # ---------- fenêtres modales ----------

    def viewer(self, title: str, content: list[tuple[str, int]]) -> None:
        offset = 0
        while True:
            std = self.stdscr
            std.erase()
            height, width = std.getmaxyx()
            put(std, 0, 0, " " + title, style(TITLE) | curses.A_BOLD, width)
            visible = max(1, height - 2)
            for row, (text, attr) in enumerate(content[offset : offset + visible]):
                put(std, 1 + row, 0, text, attr, width)
            put(std, height - 1, 0,
                " j/k défiler | PgUp/PgDn page | g/G début/fin | q/Echap fermer",
                style(DIM), width)
            std.refresh()
            key = std.getch()
            if key == curses.KEY_RESIZE:
                continue
            char = chr(key) if 0 <= key < 256 else None
            if char in ("q", "Q", "\x1b"):
                return
            if key == curses.KEY_DOWN or char == "j":
                offset = min(len(content) - visible, offset + 1)
            elif key == curses.KEY_UP or char == "k":
                offset = max(0, offset - 1)
            elif key == curses.KEY_NPAGE or char == " ":
                offset = min(len(content) - visible, offset + visible)
            elif key == curses.KEY_PPAGE:
                offset = max(0, offset - visible)
            elif key == curses.KEY_HOME or char == "g":
                offset = 0
            elif key == curses.KEY_END or char == "G":
                offset = max(0, len(content) - visible)
            offset = max(0, offset)

    def search_prompt(self) -> None:
        previous = self.query
        draft = previous
        self.searching = True
        curses.curs_set(1)
        try:
            while True:
                self.draft = draft
                self.draw()
                key = self.stdscr.getch()
                char = chr(key) if 0 <= key < 256 else None
                if key in (curses.KEY_ENTER, 10, 13):
                    break
                if char == "\x1b":
                    self.apply_filter(previous)
                    return
                if key in (curses.KEY_BACKSPACE, 8, 127):
                    draft = draft[:-1]
                elif char and char.isprintable():
                    draft += char
                elif key == curses.KEY_RESIZE:
                    self.layout = compute_layout(*self.stdscr.getmaxyx())
                self.apply_filter(draft)
        finally:
            self.searching = False
            curses.curs_set(0)
        self.apply_filter(draft)

    def open_man(self, name: str) -> None:
        if shutil.which("man") is None:
            self.message = "La commande « man » n'est pas installée sur ce système"
            return
        curses.endwin()
        try:
            subprocess.call(["man", name])
        except OSError as exc:
            self.message = f"Impossible d'ouvrir man : {exc}"
        finally:
            self.stdscr.refresh()
            curses.doupdate()

    def show_source(self) -> None:
        result = self.resolved()
        if result is None:
            return
        if result.source:
            content = [(line, 0) for line in result.source.splitlines()]
        else:
            content = [
                (f" Aucun code source disponible pour « {result.command.name} »", style(BAD)),
                ("", 0),
                (f" Type détecté : {result.kind}", 0),
                (f" Emplacement : {result.location or '—'}", 0),
                (f" {result.note}", style(DIM)),
                ("", 0),
                (" Seuls les scripts, alias et fonctions shell possèdent une source lisible.", style(DIM)),
            ]
        self.viewer(f" Source de {result.command.name} — {result.location or result.kind}", content)

    def show_preview(self) -> None:
        result = self.resolved()
        if result is None:
            return
        self.viewer(f" Aperçu de {result.command.name}", self.preview_content())

    def show_help(self) -> None:
        self.viewer(" Aide — cmdnav", [(line, style(TITLE) if line.startswith("  ") else style(DIM))
                                      for line in HELP_LINES])

    # ---------- entrada ----------

    def handle(self, key: int) -> bool:
        char = chr(key) if 0 <= key < 256 else None
        if key == curses.KEY_DOWN or char == "j":
            self.move(1)
        elif key == curses.KEY_UP or char == "k":
            self.move(-1)
        elif key == curses.KEY_LEFT or char == "h":
            self.goto_category(-1)
        elif key == curses.KEY_RIGHT or char == "l":
            self.goto_category(1)
        elif key == curses.KEY_NPAGE:
            self.move(self.layout.list_height)
        elif key == curses.KEY_PPAGE:
            self.move(-self.layout.list_height)
        elif key == curses.KEY_HOME or char == "g":
            self.move(-len(self.filtered))
        elif key == curses.KEY_END or char == "G":
            self.move(len(self.filtered))
        elif char == "/":
            self.search_prompt()
        elif char == "c":
            self.apply_filter("")
        elif char == "n":
            self.goto_category(1)
        elif char == "N":
            self.goto_category(-1)
        elif char in ("\n", "\r", "m") or key == curses.KEY_ENTER:
            command = self.current()
            if command:
                self.open_man(command.name)
        elif char == "s":
            self.show_source()
        elif char in ("p", "v"):
            self.show_preview()
        elif char == "?":
            self.show_help()
        elif char in ("q", "Q") or key == 27:
            return False
        return True


def run(commands: list[Command], aliases: dict[str, Definition], functions: dict[str, Definition]) -> None:
    def wrapper(stdscr) -> None:
        init_colors()
        App(stdscr, commands, aliases, functions).run()

    curses.wrapper(wrapper)
