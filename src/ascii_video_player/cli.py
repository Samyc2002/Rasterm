"""Command-line interface for Rasterm terminal media player."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from bisect import bisect_right
from html import unescape
import json
import os
from queue import Empty, Full, Queue
import re
import shutil
import subprocess
import sys
import textwrap
from threading import Event, Thread
import time
from pathlib import Path
from typing import Iterator

from .themes import DEFAULT_THEME, THEMES, Theme, ansi_style, rgb

_RAMP = " .:-=+*#%@"


class PlayerError(Exception):
    """A user-facing media or playback error."""


@dataclass
class _PlaybackSession:
    video: subprocess.Popen
    audio: subprocess.Popen | None
    reader: Thread
    timestamp_reader: Thread
    finished: Event
    start_reading: Event
    frames: Queue[tuple[bytes, float]]
    errors: list[str]
    diagnostics: list[str]
    first_frame: tuple[bytes, float]


@dataclass(frozen=True)
class _SubtitleTrack:
    codec: str
    language: str
    title: str
    is_default: bool
    is_forced: bool


@dataclass(frozen=True)
class _SubtitleCue:
    start: float
    end: float
    text: str


def _tool(name: str) -> str:
    path = shutil.which(name)
    if path:
        return path
    executable = f"{name}.exe" if os.name == "nt" else name
    local_path = Path(__file__).resolve().parents[2] / ".tools" / "ffmpeg" / "bin" / executable
    if local_path.is_file():
        return str(local_path)
    raise PlayerError(
        f"Could not find {name}. Install FFmpeg (including {name}) and add it to PATH."
    )


def _find_sidecar_subtitle(media_path: Path) -> Path | None:
    """Find a same-name text subtitle beside the media file."""
    extensions = (".srt", ".ass", ".ssa", ".vtt")
    for extension in extensions:
        candidate = media_path.with_suffix(extension)
        if candidate.is_file():
            return candidate
    try:
        candidates = sorted(media_path.parent.iterdir(), key=lambda item: item.name.lower())
    except OSError:
        return None
    stem_prefix = f"{media_path.stem.lower()}."
    return next(
        (
            candidate for candidate in candidates
            if candidate.is_file()
            and candidate.name.lower().startswith(stem_prefix)
            and candidate.suffix.lower() in extensions
        ),
        None,
    )


_SUBTITLE_TIMESTAMP = re.compile(r"(?:(?:\d+):)?\d{1,2}:\d{2}[,.]\d{1,3}")
_FRAME_TIMESTAMP = re.compile(r"pts_time:\s*(-?\d+(?:\.\d+)?)")


def _subtitle_seconds(timestamp: str) -> float | None:
    parts = timestamp.strip().replace(",", ".").split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        if len(parts) == 3:
            hours, minutes, seconds = parts
        else:
            hours = "0"
            minutes, seconds = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except ValueError:
        return None


def _parse_subtitles(data: str) -> list[_SubtitleCue]:
    cues: list[_SubtitleCue] = []
    lines = data.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    index = 0
    while index < len(lines):
        timing_line = lines[index].strip()
        index += 1
        if "-->" not in timing_line:
            continue
        start_text, end_text = timing_line.split("-->", 1)
        start_match = _SUBTITLE_TIMESTAMP.search(start_text)
        end_match = _SUBTITLE_TIMESTAMP.search(end_text)
        if not start_match or not end_match:
            continue
        start = _subtitle_seconds(start_match.group())
        end = _subtitle_seconds(end_match.group())
        cue_lines: list[str] = []
        while index < len(lines) and lines[index].strip():
            cue_lines.append(lines[index].strip())
            index += 1
        if start is None or end is None or end <= start or not cue_lines:
            continue
        cue_text = "\n".join(cue_lines)
        cue_text = re.sub(r"<[^>]*>", "", cue_text)
        cues.append(_SubtitleCue(start, end, unescape(cue_text)))
    return cues


def _load_subtitle_cues(
    ffmpeg: str, source: Path, stream_index: int
) -> list[_SubtitleCue]:
    """Convert one text subtitle stream to SRT cues for timed terminal display."""
    try:
        result = subprocess.run(
            [
                ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(source),
                "-map", f"0:s:{stream_index}", "-c:s", "srt", "-f", "srt", "pipe:1",
            ],
            capture_output=True,
            check=False,
            timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        raise PlayerError("Timed out while reading the subtitle track.") from exc
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise PlayerError(detail or "FFmpeg could not read the selected subtitle track.")
    return _parse_subtitles(result.stdout.decode("utf-8", errors="replace"))


def _subtitle_at(
    cues: list[_SubtitleCue], starts: list[float], position: float
) -> str:
    if not cues:
        return ""
    cue_index = bisect_right(starts, position) - 1
    if cue_index < 0 or position >= cues[cue_index].end:
        return ""
    return cues[cue_index].text


def _render_subtitle(
    text: str, columns: int, first_row: int, rows: int, theme: Theme
) -> str:
    """Render readable, centered subtitle text in the strip below the video."""
    style = ansi_style("#FFFFFF", theme.background, bold=True)
    width = max(1, columns - 4)
    clean_text = re.sub(r"\{\\[^}]*\}", "", text).replace(r"\N", "\n").replace(r"\n", "\n")
    wrapped: list[str] = []
    for paragraph in clean_text.splitlines():
        wrapped.extend(textwrap.wrap(paragraph, width=width) or [""])
    wrapped = wrapped[-rows:]
    wrapped = [""] * (rows - len(wrapped)) + wrapped
    output: list[str] = []
    for offset, line in enumerate(wrapped):
        centered = line[:width].center(columns)
        output.append(f"\x1b[{first_row + offset};1H{style}{centered}\x1b[0m")
    return "".join(output)


def _probe(
    path: Path, ffprobe: str
) -> tuple[int, int, bool, str | None, bool, float | None, float | None, list[_SubtitleTrack]]:
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
        "stream=codec_type,width,height,duration,avg_frame_rate,r_frame_rate,codec_name:"
        "stream_disposition=attached_pic,default,forced:"
        "stream_side_data=side_data_type,type,inverted,view:"
        "stream_tags=stereo_mode,language,title:format=duration",
         "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        details = result.stderr.strip() or "unsupported or unreadable media"
        raise PlayerError(f"Could not inspect media: {details}")
    try:
        probe_data = json.loads(result.stdout)
        streams = probe_data.get("streams", [])
    except json.JSONDecodeError as exc:
        raise PlayerError("FFprobe returned invalid stream information.") from exc
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    subtitle_tracks = [
        _SubtitleTrack(
            codec=str(stream.get("codec_name", "unknown")),
            language=str(stream.get("tags", {}).get("language", "und")),
            title=str(stream.get("tags", {}).get("title", "")),
            is_default=bool(stream.get("disposition", {}).get("default", 0)),
            is_forced=bool(stream.get("disposition", {}).get("forced", 0)),
        )
        for stream in streams
        if stream.get("codec_type") == "subtitle"
    ]
    if video:
        stereo_layout = None
        inverted = False
        for side_data in video.get("side_data_list", []):
            if side_data.get("side_data_type") != "Stereo 3D":
                continue
            if side_data.get("view") in ("left", "right"):
                continue
            kind = str(side_data.get("type", "")).lower()
            if "side by side" in kind:
                stereo_layout = "sbs"
                inverted = bool(side_data.get("inverted", 0))
                break

        if stereo_layout is None:
            mode = str(video.get("tags", {}).get("stereo_mode", "")).lower()
            if mode in ("left_right", "right_left", "side_by_side"):
                stereo_layout = "sbs"
                inverted = mode == "right_left"
        frame_rate = None
        for rate_name in ("avg_frame_rate", "r_frame_rate"):
            try:
                frame_rate = float(Fraction(str(video.get(rate_name, "0/0"))))
            except (ValueError, ZeroDivisionError):
                continue
            if frame_rate > 0:
                break
            frame_rate = None
        duration = None
        duration_values = [probe_data.get("format", {}).get("duration")]
        duration_values.extend(stream.get("duration") for stream in streams)
        for value in duration_values:
            try:
                candidate = float(value)
            except (TypeError, ValueError):
                continue
            if candidate > 0:
                duration = candidate
                break
        return (
            int(video.get("width", 0)),
            int(video.get("height", 0)),
            has_audio,
            stereo_layout,
            inverted,
            frame_rate,
            duration,
            subtitle_tracks,
        )
    if has_audio:
        duration = None
        try:
            duration = float(probe_data.get("format", {}).get("duration"))
        except (TypeError, ValueError):
            pass
        return 0, 0, True, None, False, None, duration, subtitle_tracks
    raise PlayerError("This file has no playable audio or video stream.")


def _read_latest_frames(
    stream,
    frame_size: int,
    timestamps: Queue[float],
    frames: Queue[tuple[bytes, float]],
    finished: Event,
    start_reading: Event,
    errors: list[str],
) -> None:
    """Drain FFmpeg continuously, retaining only the newest frame for rendering."""
    try:
        frame = stream.read(frame_size)
        if not frame:
            return
        if len(frame) != frame_size:
            errors.append("FFmpeg returned an incomplete video frame.")
            return
        try:
            frame_timestamp = timestamps.get(timeout=5)
        except Empty:
            errors.append("FFmpeg did not provide a timestamp for a decoded frame.")
            return
        frames.put((frame, frame_timestamp))
        start_reading.wait()
        while True:
            frame = stream.read(frame_size)
            if not frame:
                return
            if len(frame) != frame_size:
                errors.append("FFmpeg returned an incomplete video frame.")
                return
            try:
                frame_timestamp = timestamps.get(timeout=5)
            except Empty:
                errors.append("FFmpeg did not provide a timestamp for a decoded frame.")
                return
            try:
                frames.put_nowait((frame, frame_timestamp))
            except Full:
                try:
                    frames.get_nowait()
                except Empty:
                    pass
                try:
                    frames.put_nowait((frame, frame_timestamp))
                except Full:
                    pass
    finally:
        finished.set()


def _read_frame_timestamps(stream, timestamps: Queue[float], diagnostics: list[str]) -> None:
    """Read FFmpeg showinfo timestamps while retaining useful error output."""
    for raw_line in iter(stream.readline, b""):
        line = raw_line.decode("utf-8", errors="replace").strip()
        match = _FRAME_TIMESTAMP.search(line)
        if match:
            try:
                timestamps.put(float(match.group(1)))
            except ValueError:
                diagnostics.append(line)
        elif line:
            diagnostics.append(line)
            if len(diagnostics) > 20:
                del diagnostics[:-20]


def _dimensions(
    width: int, height: int, columns: int, rows: int, half_blocks: bool = True
) -> tuple[int, int]:
    """Fit video pixels to terminal cells, using two pixel rows per block cell."""
    max_pixel_height = max(2, rows * 2)
    if width > 0 and height > 0:
        if half_blocks:
            scale = min(columns / width, max_pixel_height / height)
            output_width = max(1, min(columns, round(width * scale)))
            output_height = max(2, min(max_pixel_height, round(height * scale)))
        else:
            # Ordinary terminal glyphs are roughly twice as tall as they are wide.
            scale = min(columns / (2 * width), rows / height)
            output_width = max(1, min(columns, round(2 * width * scale)))
            output_height = max(1, min(rows, round(height * scale)))
        if half_blocks and output_height % 2:
            output_height -= 1
        return output_width, output_height
    output_height = max_pixel_height if half_blocks else max(1, rows)
    return max(1, columns), output_height


def _render_blocks(frame: bytes, width: int, height: int, left: int = 0, top: int = 0) -> str:
    """Render two RGB pixels per terminal cell with true-color half blocks."""
    output: list[str] = []
    for pixel_y in range(0, height - 1, 2):
        output.append(f"\x1b[{top + pixel_y // 2 + 1};{left + 1}H")
        row: list[str] = []
        top_row = pixel_y * width * 3
        bottom_row = (pixel_y + 1) * width * 3
        for pixel_x in range(width):
            top_pixel = top_row + pixel_x * 3
            bottom_pixel = bottom_row + pixel_x * 3
            top_red, top_green, top_blue = frame[top_pixel : top_pixel + 3]
            bottom_red, bottom_green, bottom_blue = frame[bottom_pixel : bottom_pixel + 3]
            row.append(
                f"\x1b[38;2;{top_red};{top_green};{top_blue};"
                f"48;2;{bottom_red};{bottom_green};{bottom_blue}m\u2580"
            )
        output.append("".join(row) + "\x1b[0m")
    return "".join(output)


def _render_quadrants(frame: bytes, width: int, height: int, left: int = 0, top: int = 0) -> str:
    """Render four source pixels per cell using common block-element glyphs."""
    glyphs = (
        " \u2598\u259d\u2580\u2596\u258c\u259a\u259b"
        "\u2597\u259e\u2590\u259c\u2584\u2599\u259f\u2588"
    )
    output: list[str] = []
    row_stride = width * 3
    for pixel_y in range(0, height - 1, 2):
        output.append(f"\x1b[{top + pixel_y // 2 + 1};{left + 1}H")
        top_row = pixel_y * row_stride
        bottom_row = (pixel_y + 1) * row_stride
        row: list[str] = []
        for pixel_x in range(0, width - 1, 2):
            pixel_offset = pixel_x * 3
            pixels = (
                tuple(frame[top_row + pixel_offset : top_row + pixel_offset + 3]),
                tuple(frame[top_row + pixel_offset + 3 : top_row + pixel_offset + 6]),
                tuple(frame[bottom_row + pixel_offset : bottom_row + pixel_offset + 3]),
                tuple(frame[bottom_row + pixel_offset + 3 : bottom_row + pixel_offset + 6]),
            )
            luminance = tuple(red * 299 + green * 587 + blue * 114 for red, green, blue in pixels)
            threshold = sum(luminance) // len(luminance)
            mask = sum(1 << index for index, value in enumerate(luminance) if value >= threshold)
            foreground_pixels = [pixel for index, pixel in enumerate(pixels) if mask & (1 << index)]
            background_pixels = [pixel for index, pixel in enumerate(pixels) if not mask & (1 << index)]
            if mask in (0, 15) or max(luminance) - min(luminance) < 8000:
                average = tuple(sum(pixel[channel] for pixel in pixels) // len(pixels) for channel in range(3))
                foreground = background = average
                glyph = "\u2588"
            else:
                foreground = tuple(
                    sum(pixel[channel] for pixel in foreground_pixels) // len(foreground_pixels)
                    for channel in range(3)
                )
                background = tuple(
                    sum(pixel[channel] for pixel in background_pixels) // len(background_pixels)
                    for channel in range(3)
                )
                glyph = glyphs[mask]
            row.append(
                f"\x1b[38;2;{foreground[0]};{foreground[1]};{foreground[2]};"
                f"48;2;{background[0]};{background[1]};{background[2]}m{glyph}"
            )
        output.append("".join(row) + "\x1b[0m")
    return "".join(output)


def _render_ascii(
    frame: bytes,
    width: int,
    height: int,
    left: int = 0,
    top: int = 0,
    background: str = "#000000",
) -> str:
    """Render a grayscale character ramp on the selected theme background."""
    output: list[str] = []
    cursor = 0
    background_rgb = rgb(background)
    for pixel_y in range(height):
        output.append(
            f"\x1b[{top + pixel_y + 1};{left + 1}H"
            f"\x1b[48;2;{background_rgb[0]};{background_rgb[1]};{background_rgb[2]}m"
        )
        row: list[str] = []
        for _ in range(width):
            red, green, blue = frame[cursor : cursor + 3]
            cursor += 3
            luminance = (red * 299 + green * 587 + blue * 114) // 1000
            glyph = _RAMP[luminance * (len(_RAMP) - 1) // 255]
            row.append(glyph)
        output.append("".join(row) + "\x1b[0m")
    return "".join(output)


def _paint_canvas(columns: int, rows: int, color: str) -> str:
    """Paint every visible terminal cell with the selected theme background."""
    red, green, blue = rgb(color)
    background = f"\x1b[48;2;{red};{green};{blue}m"
    blank_row = " " * columns
    output = [background]
    for row in range(1, rows + 1):
        output.append(f"\x1b[{row};1H{blank_row}")
    output.extend(("\x1b[0m", "\x1b[H"))
    return "".join(output)


def _poll_keys() -> set[str]:
    """Read pending playback controls without blocking the render loop."""
    keys: set[str] = set()
    if os.name == "nt":
        import msvcrt

        while msvcrt.kbhit():
            key = msvcrt.getwch()
            if key in ("\x00", "\xe0"):
                # Windows reports arrows as a prefix followed by a scan code.
                # The second character belongs to the same key event even if
                # kbhit() briefly reports no additional character.
                key = msvcrt.getwch()
                mapped = {"H": "up", "P": "down", "K": "left", "M": "right"}.get(key)
                if mapped:
                    keys.add(mapped)
            elif key in ("\r", "\n"):
                keys.add("enter")
            elif key == "\x1b":
                keys.add("escape")
            else:
                keys.add({"\x08": "backspace"}.get(key, key.lower()))
        return keys
    import select

    while select.select([sys.stdin], [], [], 0)[0]:
        key = sys.stdin.read(1)
        if key == "\x1b":
            sequence = ""
            for _ in range(2):
                readable, _, _ = select.select([sys.stdin], [], [], 0.01)
                if not readable:
                    break
                sequence += sys.stdin.read(1)
            keys.add({"[A": "up", "[B": "down", "[D": "left", "[C": "right"}.get(sequence, "escape"))
        elif key in ("\r", "\n"):
            keys.add("enter")
        else:
            keys.add("backspace" if key == "\x7f" else key.lower())
    return keys


def _format_time(seconds: float) -> str:
    whole_seconds = max(0, int(seconds))
    hours, remainder = divmod(whole_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"


def _render_hud(
    columns: int,
    first_row: int,
    title: str,
    position: float,
    duration: float | None,
    volume: int,
    paused: bool,
    theme: Theme,
) -> str:
    """Draw the framed player controls and status at the bottom of the terminal."""
    width = max(1, columns)
    inner_width = max(0, width - 2)
    title_color = ansi_style(theme.primary, theme.background, bold=True)
    body = ansi_style(theme.foreground, theme.background)
    accent = ansi_style(theme.secondary, theme.background)
    volume_color = ansi_style(theme.error if volume == 0 else theme.tertiary, theme.background)
    dim = ansi_style(theme.outline, theme.background)
    state = "PAUSED" if paused else "PLAYING"
    max_title = max(8, width - len(state) - 18)
    display_title = title if len(title) <= max_title else title[: max_title - 1] + "…"
    heading = f" RASTERM  {display_title}  {state} "
    top = "┌" + heading[:inner_width].ljust(inner_width, "─") + "┐"

    elapsed = _format_time(position)
    total = _format_time(duration) if duration is not None else "--:--"
    progress_width = max(1, inner_width - len(elapsed) - len(total) - 2)
    ratio = min(1.0, max(0.0, position / duration)) if duration else 0.0
    marker = min(progress_width - 1, round(ratio * (progress_width - 1)))
    progress = "━" * marker + "●" + "─" * (progress_width - marker - 1)
    timeline_text = f"{elapsed} {progress} {total}"[:inner_width].ljust(inner_width)
    timeline = f"│{timeline_text}│"

    def body_row(text: str) -> str:
        return f"│{text[:inner_width].ljust(inner_width)}│"

    controls = body_row(" SPACE/P Play/Pause | H/L A/D ←/→ Seek 10s | T Themes | C Subs ")
    volume_width = 10
    filled = round(volume * volume_width / 100)
    volume_bar = "█" * filled + "░" * (volume_width - filled)
    volume_text = (
        f" Volume {volume_bar} {volume:3d}%   |   -/S/K/↓ Down   +/W/J/↑ Up   |   Q/Esc Quit "
    )
    volume_row = body_row(volume_text)
    bottom = "└" + "─" * inner_width + "┘"
    rendered = (
        (f"{title_color}{top}{dim}", first_row),
        (f"{accent}{timeline}", first_row + 1),
        (f"{body}{controls}", first_row + 2),
        (f"{volume_color}{volume_row}", first_row + 3),
        (f"{dim}{bottom}", first_row + 4),
    )
    return "".join(
        f"\x1b[{row};1H\x1b[2K{line}\x1b[0m" for line, row in rendered
    )


def _render_theme_menu(
    columns: int,
    rows: int,
    selected_index: int,
    preview_name: str,
    theme: Theme,
) -> str:
    """Draw a centered, keyboard-navigable theme preview panel."""
    names = tuple(THEMES)
    panel_width = min(columns, max(10, min(58, columns - 2)))
    inner_width = panel_width - 2
    visible_count = min(len(names), max(1, rows - 9))
    panel_height = visible_count + 7
    left = max(0, (columns - panel_width) // 2)
    top = max(0, (rows - panel_height) // 2)
    first_visible = max(0, min(selected_index - visible_count + 1, len(names) - visible_count))
    foreground = ansi_style(theme.foreground, theme.background)
    accent = ansi_style(theme.primary, theme.background, bold=True)
    selected_style = ansi_style(theme.background, theme.primary, bold=True)
    border = ansi_style(theme.outline, theme.background)

    def draw_line(row: int, text: str, style: str) -> str:
        content = text[:inner_width].ljust(inner_width)
        line = f"│{content}│"
        # Overwrite only the centered panel. Erasing the full terminal row
        # would punch transparent horizontal bars through the video backdrop.
        return f"\x1b[{top + row + 1};{left + 1}H{style}{line}\x1b[0m"

    output = [
        f"\x1b[{top + 1};{left + 1}H{border}┌{'─' * inner_width}┐\x1b[0m",
        draw_line(1, "  THEME PREVIEW", accent),
        draw_line(2, "  Up/Down preview   Enter apply   Esc restore", foreground),
        f"\x1b[{top + 4};{left + 1}H{border}├{'─' * inner_width}┤\x1b[0m",
    ]
    for row, name in enumerate(names[first_visible : first_visible + visible_count], start=4):
        index = first_visible + row - 4
        marker = "›" if index == selected_index else " "
        label = f" {marker} {name}"
        style = selected_style if index == selected_index else foreground
        output.append(draw_line(row, label, style))
    output.append(draw_line(visible_count + 4, f"  Previewing: {preview_name}", accent))
    output.append(draw_line(visible_count + 5, "  Enter keeps this theme for the current session", foreground))
    output.append(
        f"\x1b[{top + panel_height};{left + 1}H{border}└{'─' * inner_width}┘\x1b[0m"
    )
    return "".join(output)


@contextmanager
def _keyboard_mode() -> Iterator[None]:
    """Enable single-key input on POSIX and restore the terminal afterward."""
    if os.name != "nt" and sys.stdin.isatty():
        import termios
        import tty

        descriptor = sys.stdin.fileno()
        previous = termios.tcgetattr(descriptor)
        try:
            tty.setcbreak(descriptor)
            yield
        finally:
            termios.tcsetattr(descriptor, termios.TCSADRAIN, previous)
    else:
        yield


def play(
    path: Path,
    fps: int,
    color: bool,
    stereo: str,
    density: str,
    theme_name: str,
    subtitle_selection: str,
    subtitle_file: Path | None,
) -> None:
    theme = THEMES[theme_name]
    ffmpeg = _tool("ffmpeg")
    ffprobe = _tool("ffprobe")
    (
        media_width,
        media_height,
        has_audio,
        stereo_layout,
        inverted,
        source_fps,
        duration,
        subtitle_tracks,
    ) = _probe(path, ffprobe)
    ffplay = _tool("ffplay") if has_audio else None
    if has_audio and not ffplay:
        raise PlayerError("Could not find ffplay. Install the complete FFmpeg package and add it to PATH.")

    columns, terminal_rows = shutil.get_terminal_size((80, 24))
    subtitle_rows = 2
    video_rows = max(1, terminal_rows - 5 - subtitle_rows)
    eye = stereo if stereo in ("left", "right") else None
    if stereo == "auto":
        eye = "left" if stereo_layout or (media_height and media_width / media_height >= 3.0) else None
    if eye and stereo_layout is None:
        stereo_layout = "sbs"
        inverted = False

    if eye and media_width and stereo_layout == "sbs":
        source_aspect = media_width / media_height
        display_aspect = source_aspect if source_aspect <= 2.2 else source_aspect / 2
        width, height = _dimensions(
            round(display_aspect * 1000), 1000, columns, video_rows, half_blocks=color
        )
        selected_left = (eye == "left") != inverted
        crop_width = max(1, media_width // 2)
        crop_x = 0 if selected_left else media_width - crop_width
        crop_filter = f"crop={crop_width}:{media_height}:{crop_x}:0"
    else:
        width, height = _dimensions(
            media_width, media_height, columns, video_rows, half_blocks=color
        )
        crop_filter = None
    if color and density == "high":
        width *= 2

    selected_subtitle_index: int | None = None
    selected_subtitle_file: Path | None = None
    if media_width:
        if subtitle_file is not None:
            if not subtitle_file.is_file():
                raise PlayerError(f"Subtitle file does not exist: {subtitle_file}")
            selected_subtitle_file = subtitle_file
        elif subtitle_selection != "off":
            if subtitle_selection == "auto":
                text_track_indices = [
                    index for index, track in enumerate(subtitle_tracks)
                    if track.codec not in {
                        "dvd_subtitle", "dvb_subtitle", "hdmv_pgs_subtitle", "xsub"
                    }
                ]
                selected_subtitle_index = next(
                    (index for index in text_track_indices if subtitle_tracks[index].is_default),
                    next(
                        (index for index in text_track_indices if subtitle_tracks[index].is_forced),
                        text_track_indices[0] if text_track_indices else None,
                    ),
                )
                if selected_subtitle_index is None:
                    selected_subtitle_file = _find_sidecar_subtitle(path)
            else:
                try:
                    selected_subtitle_index = int(subtitle_selection)
                except ValueError as exc:
                    raise PlayerError("Subtitle selection must be 'auto', 'off', or a zero-based track number.") from exc
                if not 0 <= selected_subtitle_index < len(subtitle_tracks):
                    raise PlayerError(
                        f"Subtitle track {selected_subtitle_index} is unavailable; "
                        f"this file has {len(subtitle_tracks)} subtitle track(s)."
                    )

    if selected_subtitle_index is not None:
        selected_track = subtitle_tracks[selected_subtitle_index]
        if selected_track.codec in {
            "dvd_subtitle", "dvb_subtitle", "hdmv_pgs_subtitle", "xsub"
        }:
            raise PlayerError(
                "The selected subtitle track is image-based and cannot be shown as terminal text. "
                "Choose a text track or pass an SRT/ASS/VTT file with --subtitle-file."
            )
        selected_subtitle_file = path
    subtitle_cues = (
        _load_subtitle_cues(
            ffmpeg,
            selected_subtitle_file,
            selected_subtitle_index if selected_subtitle_index is not None else 0,
        )
        if selected_subtitle_file is not None
        else []
    )
    subtitle_starts = [cue.start for cue in subtitle_cues]

    if media_width:
        target_fps = min(float(fps), source_fps) if source_fps else float(fps)
        video_filters: list[str] = []
        if crop_filter:
            video_filters.insert(0, crop_filter)
        video_filters += [
            f"fps={target_fps:.6g}",
            f"scale={width}:{height}:flags=fast_bilinear",
            "format=rgb24",
        ]
    else:
        filters = f"showwaves=s={width}x{height}:mode=cline:rate={fps},format=rgb24,showinfo"

    def ffmpeg_command(position: float, realtime: bool, one_frame: bool = False) -> list[str]:
        command = [ffmpeg, "-hide_banner", "-loglevel", "info", "-nostats"]
        if position > 0:
            command += ["-ss", f"{position:.3f}"]
        if realtime:
            command.append("-re")
        command += ["-i", str(path)]
        if media_width:
            command += ["-map", "0:v:0", "-vf", ",".join(video_filters + ["showinfo"])]
        else:
            command += ["-filter_complex", f"[0:a:0]{filters}[wave]", "-map", "[wave]"]
        command += ["-an", "-sn", "-dn", "-pix_fmt", "rgb24"]
        if one_frame:
            command += ["-frames:v", "1"]
        command += ["-f", "rawvideo", "pipe:1"]
        return command

    frame_size = width * height * 3

    def decode_still(position: float) -> bytes:
        try:
            result = subprocess.run(
                ffmpeg_command(position, realtime=False, one_frame=True),
                capture_output=True,
                check=False,
                timeout=30,
            )
        except subprocess.TimeoutExpired as exc:
            raise PlayerError("Timed out while seeking to that position.") from exc
        if result.returncode or len(result.stdout) < frame_size:
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            raise PlayerError(detail or "FFmpeg could not decode a frame at that position.")
        return result.stdout[:frame_size]

    def start_pipeline(position: float, volume: int) -> _PlaybackSession:
        video = subprocess.Popen(
            ffmpeg_command(position, realtime=True),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        finished = Event()
        start_reading = Event()
        timestamps: Queue[float] = Queue()
        frames: Queue[tuple[bytes, float]] = Queue(maxsize=1)
        errors: list[str] = []
        diagnostics: list[str] = []
        reader = Thread(
            target=_read_latest_frames,
            args=(video.stdout, frame_size, timestamps, frames, finished, start_reading, errors),
            name="ascii-video-frame-reader",
            daemon=True,
        )
        timestamp_reader = Thread(
            target=_read_frame_timestamps,
            args=(video.stderr, timestamps, diagnostics),
            name="ascii-video-timestamp-reader",
            daemon=True,
        )
        audio = None
        try:
            timestamp_reader.start()
            reader.start()
            deadline = time.monotonic() + 15
            first_frame = None
            while first_frame is None:
                try:
                    first_frame = frames.get(timeout=0.1)
                except Empty:
                    if finished.is_set():
                        return_code = video.wait()
                        timestamp_reader.join(timeout=1)
                        detail = "\n".join(diagnostics).strip()
                        if errors:
                            raise PlayerError(errors[0])
                        raise PlayerError(detail or f"FFmpeg ended before producing a frame (exit code {return_code}).")
                    if time.monotonic() >= deadline:
                        raise PlayerError("Timed out waiting for FFmpeg to produce the first frame.")
            if has_audio and ffplay:
                audio_command = [
                    ffplay, "-nodisp", "-autoexit", "-loglevel", "error",
                    "-volume", str(volume),
                ]
                if position > 0:
                    audio_command += ["-ss", f"{position:.3f}"]
                audio_command.append(str(path))
                audio = subprocess.Popen(
                    audio_command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            start_reading.set()
            return _PlaybackSession(
                video,
                audio,
                reader,
                timestamp_reader,
                finished,
                start_reading,
                frames,
                errors,
                diagnostics,
                first_frame,
            )
        except Exception:
            start_reading.set()
            for process in (video, audio):
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)
            if reader.is_alive():
                reader.join(timeout=2)
            if timestamp_reader.is_alive():
                timestamp_reader.join(timeout=2)
            for stream in (video.stdout, video.stderr):
                if stream:
                    stream.close()
            raise

    def stop_pipeline(session: _PlaybackSession | None) -> None:
        if session is None:
            return
        session.start_reading.set()
        for process in (session.video, session.audio):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
        if session.reader.is_alive():
            session.reader.join(timeout=2)
        if session.timestamp_reader.is_alive():
            session.timestamp_reader.join(timeout=2)
        for stream in (session.video.stdout, session.video.stderr):
            if stream:
                stream.close()

    def render_frame(frame_to_render: bytes, palette: Theme) -> str:
        renderer = (
            _render_ascii if not color else
            _render_blocks if density == "standard" else
            _render_quadrants
        )
        if not color:
            render_columns, render_rows = width, height
        elif density == "standard":
            render_columns, render_rows = width, height // 2
        else:
            render_columns, render_rows = width // 2, height // 2
        left = max(0, (columns - render_columns) // 2)
        top = max(0, (video_rows - render_rows) // 2)
        if renderer is _render_ascii:
            return renderer(frame_to_render, width, height, left, top, palette.background)
        return renderer(frame_to_render, width, height, left, top)

    rendered_rows = height if not color else height // 2
    subtitle_first_row = max(0, (video_rows - rendered_rows) // 2) + rendered_rows + 1
    subtitles_enabled = True
    subtitle_text = _subtitle_at(subtitle_cues, subtitle_starts, 0.0)

    def redraw_screen(frame_to_render: bytes | None, menu_index: int | None = None) -> None:
        nonlocal theme
        sys.stdout.write(_paint_canvas(columns, terminal_rows, theme.background))
        if frame_to_render is not None:
            sys.stdout.write(render_frame(frame_to_render, theme))
        sys.stdout.write(
            _render_subtitle(
                subtitle_text, columns, subtitle_first_row, subtitle_rows, theme
            )
        )
        sys.stdout.write(
            _render_hud(
                columns,
                terminal_rows - 4,
                path.name,
                base_position,
                duration,
                volume,
                paused,
                theme,
            )
        )
        if menu_index is not None:
            sys.stdout.write(
                _render_theme_menu(
                    columns, terminal_rows, menu_index, theme_name, theme
                )
            )
        sys.stdout.flush()

    session = None
    paused = False
    volume = 80
    base_position = 0.0
    session_base_position = 0.0
    displayed_position = 0.0
    started_at = time.monotonic()
    frame = None
    frame_position: float | None = None
    last_frame = None
    user_quit = False
    theme_menu_open = False
    menu_was_paused = False
    previous_theme_name = theme_name
    selected_theme_index = tuple(THEMES).index(theme_name)
    theme_names = tuple(THEMES)
    try:
        session = start_pipeline(base_position, volume)
        session_base_position = base_position
        frame, frame_timestamp = session.first_frame
        frame_position = session_base_position + frame_timestamp
        displayed_position = frame_position
        subtitle_text = (
            _subtitle_at(subtitle_cues, subtitle_starts, displayed_position)
            if subtitles_enabled else ""
        )
        last_frame = frame
        started_at = time.monotonic()
        sys.stdout.write("\x1b[?25l")
        redraw_screen(frame)
        frame = None
        last_status = 0.0
        with _keyboard_mode():
            while True:
                now = time.monotonic()
                position = base_position if paused else base_position + now - started_at
                if duration is not None:
                    position = min(position, duration)

                keys = _poll_keys()
                if "q" in keys or ("escape" in keys and not theme_menu_open):
                    user_quit = True
                    break

                if theme_menu_open:
                    navigation = int("down" in keys) - int("up" in keys)
                    if navigation:
                        selected_theme_index = (selected_theme_index + navigation) % len(theme_names)
                        theme_name = theme_names[selected_theme_index]
                        theme = THEMES[theme_name]
                        preview_frame = frame if frame is not None else last_frame
                        redraw_screen(preview_frame, selected_theme_index)
                        if preview_frame is not None:
                            last_frame = preview_frame
                            frame = None
                        last_status = now
                    elif "enter" in keys or "escape" in keys:
                        if "escape" in keys:
                            theme_name = previous_theme_name
                            theme = THEMES[theme_name]
                        theme_menu_open = False
                        paused = True
                        preview_frame = frame if frame is not None else last_frame
                        redraw_screen(preview_frame)
                        if preview_frame is not None:
                            last_frame = preview_frame
                        frame = None
                        if not menu_was_paused:
                            session = start_pipeline(base_position, volume)
                            session_base_position = base_position
                            paused = False
                            frame, frame_timestamp = session.first_frame
                            frame_position = session_base_position + frame_timestamp
                            displayed_position = frame_position
                            last_frame = frame
                            subtitle_text = (
                                _subtitle_at(subtitle_cues, subtitle_starts, displayed_position)
                                if subtitles_enabled else ""
                            )
                            started_at = time.monotonic()
                            redraw_screen(frame)
                            frame = None
                            frame_position = None
                        last_status = now
                    else:
                        time.sleep(0.05)
                    continue

                if "t" in keys:
                    theme_menu_open = True
                    menu_was_paused = paused
                    previous_theme_name = theme_name
                    selected_theme_index = theme_names.index(theme_name)
                    preview_frame = frame if frame is not None else last_frame
                    if session is not None:
                        while True:
                            try:
                                preview_frame, frame_timestamp = session.frames.get_nowait()
                                displayed_position = session_base_position + frame_timestamp
                            except Empty:
                                break
                        stop_pipeline(session)
                        session = None
                    base_position = displayed_position
                    paused = True
                    try:
                        preview_frame = decode_still(base_position)
                        displayed_position = base_position
                    except PlayerError:
                        # Keep the most recent decoded frame visible if a source
                        # cannot seek accurately to the pause timestamp.
                        pass
                    subtitle_text = (
                        _subtitle_at(subtitle_cues, subtitle_starts, displayed_position)
                        if subtitles_enabled else ""
                    )
                    redraw_screen(preview_frame, selected_theme_index)
                    if preview_frame is not None:
                        last_frame = preview_frame
                    frame = None
                    last_status = now
                    continue

                if "c" in keys:
                    subtitles_enabled = not subtitles_enabled
                    subtitle_text = (
                        _subtitle_at(subtitle_cues, subtitle_starts, displayed_position)
                        if subtitles_enabled else ""
                    )
                    sys.stdout.write(
                        _render_subtitle(
                            subtitle_text, columns, subtitle_first_row, subtitle_rows, theme
                        )
                    )
                    sys.stdout.flush()

                seek_forward = bool(keys & {"right", "d", "l"})
                seek_backward = bool(keys & {"left", "a", "h"})
                volume_up = bool(keys & {"up", "w", "j", "+", "="})
                volume_down = bool(keys & {"down", "s", "k", "-", "_"})
                seek_delta = 10 * (int(seek_forward) - int(seek_backward))
                volume_delta = 5 * (int(volume_up) - int(volume_down))
                toggle_pause = " " in keys or "p" in keys
                action = bool(seek_delta or volume_delta or toggle_pause)
                was_paused = paused
                if toggle_pause:
                    paused = not paused
                    if paused and not seek_delta:
                        position = displayed_position
                if volume_delta:
                    volume = max(0, min(100, volume + volume_delta))
                if seek_delta:
                    position = max(0.0, position + seek_delta)
                    if duration is not None:
                        position = min(position, max(0.0, duration - 0.05))
                if action:
                    base_position = position
                    stop_pipeline(session)
                    session = None
                    if not paused:
                        session = start_pipeline(base_position, volume)
                        session_base_position = base_position
                        frame, frame_timestamp = session.first_frame
                        frame_position = session_base_position + frame_timestamp
                        displayed_position = frame_position
                        started_at = time.monotonic()
                    else:
                        if seek_delta:
                            frame = decode_still(base_position)
                            frame_position = base_position
                            displayed_position = base_position
                    last_status = 0.0
                elif was_paused:
                    time.sleep(0.05)

                if not paused and session:
                    if frame is None:
                        try:
                            frame, frame_timestamp = session.frames.get(timeout=0.03)
                            frame_position = session_base_position + frame_timestamp
                        except Empty:
                            if session.finished.is_set() and session.frames.empty():
                                return_code = session.video.wait()
                                session.timestamp_reader.join(timeout=1)
                                if session.errors:
                                    raise PlayerError(session.errors[0])
                                if return_code:
                                    detail = "\n".join(session.diagnostics).strip()
                                    raise PlayerError(detail or "FFmpeg could not decode this media file.")
                                break
                    while frame is not None:
                        try:
                            frame, frame_timestamp = session.frames.get_nowait()
                            frame_position = session_base_position + frame_timestamp
                        except Empty:
                            break
                if frame is not None:
                    if frame_position is not None:
                        displayed_position = frame_position
                    sys.stdout.write(render_frame(frame, theme))
                    sys.stdout.flush()
                    last_frame = frame
                    frame = None
                    frame_position = None
                    visible_subtitle = (
                        _subtitle_at(subtitle_cues, subtitle_starts, displayed_position)
                        if subtitles_enabled else ""
                    )
                    if visible_subtitle != subtitle_text:
                        subtitle_text = visible_subtitle
                        sys.stdout.write(
                            _render_subtitle(
                                subtitle_text,
                                columns,
                                subtitle_first_row,
                                subtitle_rows,
                                theme,
                            )
                        )
                        sys.stdout.flush()

                if now - last_status >= 0.2:
                    sys.stdout.write(
                        _render_hud(
                            columns,
                            terminal_rows - 4,
                            path.name,
                            position,
                            duration,
                            volume,
                            paused,
                            theme,
                        )
                    )
                    sys.stdout.flush()
                    last_status = now
        if session and not user_quit:
            session.video.wait()
            if session.audio and session.audio.poll() is None:
                session.audio.wait()
    except KeyboardInterrupt:
        pass
    finally:
        stop_pipeline(session)
        sys.stdout.write("\x1b[0m\x1b[?25h\n")
        sys.stdout.flush()


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="rasterm",
        description="Play video or audio in your terminal using colored blocks.",
    )
    parser.add_argument(
        "file", type=Path, nargs="?",
        help="media file to play (opens the file browser when omitted)",
    )
    parser.add_argument("--fps", type=int, default=60, help="maximum output frame rate (default: 60)")
    parser.add_argument(
        "--no-color", action="store_true",
        help="render grayscale ASCII on the selected theme background",
    )
    parser.add_argument(
        "--stereo", choices=("auto", "left", "right", "off"), default="auto",
        help="show one eye for detected side-by-side 3D video (default: auto)",
    )
    parser.add_argument(
        "--density", choices=("high", "standard"), default="high",
        help="use 2x2 quadrant blocks or standard half-blocks (default: high)",
    )
    parser.add_argument(
        "--theme", choices=tuple(THEMES), default=DEFAULT_THEME,
        help=f"set the interface color theme (default: {DEFAULT_THEME})",
    )
    subtitle_options = parser.add_mutually_exclusive_group()
    subtitle_options.add_argument(
        "--subtitle", default="auto", metavar="TRACK",
        help="embedded subtitle track number (zero-based), 'auto' for the default track, or 'off'",
    )
    subtitle_options.add_argument(
        "--subtitle-file", type=Path, metavar="PATH",
        help="render an external SRT, ASS, SSA, or WebVTT subtitle file",
    )
    args = parser.parse_args()
    if args.fps < 1 or args.fps > 120:
        parser.error("--fps must be between 1 and 120")
    if args.file is not None and not args.file.is_file():
        parser.error(f"file does not exist: {args.file}")
    if args.subtitle_file is not None and not args.subtitle_file.is_file():
        parser.error(f"subtitle file does not exist: {args.subtitle_file}")
    if args.subtitle not in (None, "auto", "off"):
        try:
            if int(args.subtitle) < 0:
                raise ValueError
        except ValueError:
            parser.error("--subtitle must be 'auto', 'off', or a non-negative zero-based track number")
    if not sys.stdout.isatty():
        parser.error("playback requires an interactive terminal")
    try:
        media_file = args.file.resolve() if args.file else None
        fps, color, stereo, density, theme = args.fps, not args.no_color, args.stereo, args.density, args.theme
        subtitle = args.subtitle or "auto"
        subtitle_file = args.subtitle_file.resolve() if args.subtitle_file else None
        if media_file is None:
            from .launcher import interactive_launch
            selection = interactive_launch(Path.cwd(), fps, color, stereo, density, theme, subtitle)
            if selection is None:
                return 0
            media_file = selection.path
            fps, color, stereo, density, theme, subtitle = (
                selection.fps, selection.color, selection.stereo,
                selection.density, selection.theme, selection.subtitle,
            )
        play(media_file, fps, color, stereo, density, theme, subtitle, subtitle_file)
    except PlayerError as exc:
        print(f"rasterm: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
