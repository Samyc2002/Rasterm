"""Terminal palettes adapted from Ryoku's named color-scheme catalog.

Source: https://github.com/Ryoku-dev/ryoku/blob/main/ryoku/hub/quickshell/schema/ThemeCatalog.js
The seven roles mirror its preview palette: background, foreground, primary,
secondary, tertiary, error, and outline.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    background: str
    foreground: str
    primary: str
    secondary: str
    tertiary: str
    error: str
    outline: str


THEMES = {
    "Catppuccin Mocha": Theme(
        "#1e1e2e", "#cdd6f4", "#b4befe", "#f2cdcd", "#94e2d5", "#f38ba8", "#a6adc8"
    ),
    "Dracula": Theme(
        "#282A36", "#F8F8F2", "#BD93F9", "#FF79C6", "#8BE9FD", "#FF5555", "#6272A4"
    ),
    "Everforest Dark Medium": Theme(
        "#232A2E", "#D3C6AA", "#A7C080", "#7FBBB3", "#83C092", "#E67E80", "#7A8478"
    ),
    "Gruvbox Dark Medium": Theme(
        "#282828", "#EBDBB2", "#83A598", "#B8BB26", "#8EC07C", "#FB4934", "#928374"
    ),
    "Kanagawa Wave": Theme(
        "#1F1F28", "#DCD7BA", "#7E9CD8", "#957FB8", "#7AA89F", "#E82424", "#938AA9"
    ),
    "Nord Dark": Theme(
        "#2E3440", "#ECEFF4", "#88C0D0", "#81A1C1", "#8FBCBB", "#BF616A", "#4C566A"
    ),
    "One Dark": Theme(
        "#282C34", "#ABB2BF", "#61AFEF", "#C678DD", "#56B6C2", "#E06C75", "#636D83"
    ),
    "Rose Pine": Theme(
        "#191724", "#E0DEF4", "#C4A7E7", "#9CCFD8", "#EBBCBA", "#EB6F92", "#6E6A86"
    ),
    "Solarized Dark": Theme(
        "#002b36", "#93a1a1", "#268bd2", "#2aa198", "#b58900", "#dc322f", "#839496"
    ),
    "Tokyo Night": Theme(
        "#1a1b26", "#a9b1d6", "#7aa2f7", "#bb9af7", "#73daca", "#f7768e", "#9aa5ce"
    ),
}

DEFAULT_THEME = "One Dark"


def rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert a #RRGGBB palette value into an RGB tuple."""
    value = hex_color.removeprefix("#")
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))


def ansi_style(foreground: str, background: str, bold: bool = False) -> str:
    """Build an ANSI true-color style for two palette colors."""
    foreground_rgb = rgb(foreground)
    background_rgb = rgb(background)
    bold_code = "1;" if bold else ""
    return (
        f"\x1b[{bold_code}38;2;{foreground_rgb[0]};{foreground_rgb[1]};{foreground_rgb[2]};"
        f"48;2;{background_rgb[0]};{background_rgb[1]};{background_rgb[2]}m"
    )
