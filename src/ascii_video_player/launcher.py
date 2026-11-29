"""Interactive media browser and playback configuration."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import time

from .themes import DEFAULT_THEME, THEMES, Theme, ansi_style


@dataclass
class LaunchSelection:
    path: Path
    fps: int
    color: bool
    stereo: str
    density: str
    theme: str
    subtitle: str


def _draw(title: str, lines: list[str], theme: Theme, footer: str) -> None:
    _, height = shutil.get_terminal_size((100, 30))
    width = max(36, min(shutil.get_terminal_size((100, 30)).columns - 4, 96))
    inner = width - 2
    accent = ansi_style(theme.primary, theme.background, bold=True)
    body = ansi_style(theme.foreground, theme.background)
    muted = ansi_style(theme.outline, theme.background)
    border = ansi_style(theme.outline, theme.background)
    visible = lines[:max(1, height - 8)]
    output = ["\x1b[2J\x1b[H", "\n" * max(0, (height - len(visible) - 8) // 2)]
    output.append(
        f"{border}╭{'─' * inner}╮\n"
        f"{border}│{accent}{title.center(inner)}{border}│\n"
        f"{border}├{'─' * inner}┤\n"
    )
    for line in visible:
        output.append(f"{border}│{body}{line[:inner].ljust(inner)}{border}│\n")
    for _ in range(max(0, height - len(visible) - 8)):
        output.append(f"{border}│{' ' * inner}│\n")
    output.append(f"{border}├{'─' * inner}┤\n")
    output.append(f"{border}│{muted}{footer[:inner].ljust(inner)}{border}│\n")
    output.append(f"{border}╰{'─' * inner}╯\x1b[0m")
    print(''.join(output), end='', flush=True)


def _read_keys() -> set[str]:
    from .cli import _keyboard_mode, _poll_keys

    with _keyboard_mode():
        while True:
            keys = _poll_keys()
            if keys:
                return keys
            time.sleep(0.04)


def _browse(start: Path, theme_name: str) -> Path | None:
    folder = start.resolve()
    cursor = 0
    show_hidden = False

    while True:
        try:
            entries = list(folder.iterdir())
        except OSError:
            entries = []
        entries = [
            entry for entry in entries
            if (show_hidden or not entry.name.startswith('.'))
            and (entry.is_dir() or entry.is_file())
        ]
        entries.sort(key=lambda entry: (not entry.is_dir(), entry.name.casefold()))

        _, terminal_rows = shutil.get_terminal_size((100, 30))
        visible_rows = max(1, terminal_rows - 14)
        cursor = min(cursor, max(0, len(entries) - 1))
        first = max(0, min(cursor - visible_rows // 2, len(entries) - visible_rows))
        lines = [f"  {folder}", "", "    NAME                                      TYPE       SIZE"]
        if not entries:
            lines.append("    This folder is empty.")

        for index, entry in enumerate(entries[first:first + visible_rows], first):
            try:
                size = "—" if entry.is_dir() else f"{entry.stat().st_size / 1_000_000:.1f} MB"
            except OSError:
                size = "?"
            kind = "DIR" if entry.is_dir() else (entry.suffix[1:].upper()[:8] or "FILE")
            marker = "›" if index == cursor else " "
            lines.append(f"  {marker} {entry.name[:39]:39} {kind:8} {size:>9}")

        _draw(
            "RASTERM  /  MEDIA LIBRARY", lines, THEMES[theme_name],
            " ↑/↓ Move   Enter Open   Backspace Parent   . Hidden files   Esc Quit ",
        )
        keys = _read_keys()
        if "q" in keys or "escape" in keys:
            return None
        if "." in keys:
            show_hidden = not show_hidden
            cursor = 0
        elif "up" in keys and entries:
            cursor = (cursor - 1) % len(entries)
        elif "down" in keys and entries:
            cursor = (cursor + 1) % len(entries)
        elif "backspace" in keys and folder.parent != folder:
            folder = folder.parent
            cursor = 0
        elif "enter" in keys and entries:
            chosen = entries[cursor]
            if chosen.is_dir():
                folder = chosen.resolve()
                cursor = 0
            else:
                return chosen.resolve()


def _configure(path: Path, initial: LaunchSelection) -> LaunchSelection | bool:
    option_rows: list[tuple[str, list[object]]] = [
        ("Frame rate", [24, 30, 48, 60, 90, 120]),
        ("Color rendering", [True, False]),
        ("Stereo view", ["auto", "left", "right", "off"]),
        ("Pixel density", ["high", "standard"]),
        ("Color theme", list(THEMES)),
        ("Subtitles", ["auto", "off"]),
        ("Start playback", []),
        ("Back to files", []),
    ]
    values: list[object] = [
        initial.fps, initial.color, initial.stereo, initial.density,
        initial.theme, initial.subtitle,
    ]
    cursor = 0

    while True:
        lines = [f"  FILE  {path.name}", f"  PATH  {path.parent}", ""]
        for index, (label, choices) in enumerate(option_rows):
            marker = "›" if cursor == index else " "
            if choices:
                value = values[index]
                display = ("On" if value else "Off") if isinstance(value, bool) else str(value)
                lines.append(f"  {marker} {label:<24} ‹  {display}  ›")
            else:
                lines.append(f"  {marker} {label}")
        lines.append("")
        _draw(
            "PLAYBACK OPTIONS", lines, THEMES[str(values[4])],
            " ↑/↓ Select option   ←/→ Change value   Enter Start   Esc Back ",
        )
        keys = _read_keys()
        if "escape" in keys or "q" in keys:
            return False
        if "up" in keys:
            cursor = (cursor - 1) % len(option_rows)
        elif "down" in keys:
            cursor = (cursor + 1) % len(option_rows)
        elif cursor == 6 and "enter" in keys:
            return LaunchSelection(
                path, int(values[0]), bool(values[1]), str(values[2]),
                str(values[3]), str(values[4]), str(values[5]),
            )
        elif cursor == 7 and "enter" in keys:
            return False
        elif option_rows[cursor][1] and keys & {"left", "right", "enter"}:
            choices = option_rows[cursor][1]
            current = values[cursor]
            choice_index = choices.index(current) if current in choices else 0
            step = -1 if "left" in keys else 1
            values[cursor] = choices[(choice_index + step) % len(choices)]


def interactive_launch(
    start: Path,
    fps: int,
    color: bool,
    stereo: str,
    density: str,
    theme: str = DEFAULT_THEME,
    subtitle: str = "auto",
) -> LaunchSelection | None:
    """Browse for media and configure playback before starting."""
    folder = start.resolve()
    while True:
        path = _browse(folder, theme)
        if path is None:
            return None
        selection = _configure(
            path, LaunchSelection(path, fps, color, stereo, density, theme, subtitle)
        )
        if isinstance(selection, LaunchSelection):
            return selection
        folder = path.parent
