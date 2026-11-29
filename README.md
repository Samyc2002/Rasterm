# Rasterm

Rasterm is a terminal media player that renders video as colorful block art, with synchronized subtitles, playback controls, and customizable themes. FFmpeg handles decoding, so playback supports the formats and codecs available in your FFmpeg build, including MKV and common audio formats.

## Requirements

- Windows 10 or newer for the included setup script; Python 3.10 or newer
- A modern terminal with ANSI true-color support
- FFmpeg, FFprobe, and FFplay (the setup script installs a local FFmpeg build)

The default 60 FPS setting is a ceiling; lower-rate sources are not upsampled. If rendering falls behind, old frames are dropped to keep playback close to the audio timeline. Terminal dimensions are read at startup, so set the desired size before launching; resizing during playback is not supported yet.

## Install and run

From the project root, run setup once in PowerShell. It creates `.venv`, downloads and verifies FFmpeg under the ignored `.tools/` directory, and adds FFmpeg to your user `PATH`.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup-environment.ps1
.\.venv\Scripts\Activate.ps1
rasterm .\path\to\movie.mkv
```

The previous `ascii-video` command remains available as an alias. Use `rasterm --help` to see all playback options.

## Playback controls

- `Space` or `P`: pause or resume
- `Left` / `Right`, `A` / `D`, or `H` / `L`: seek 10 seconds
- `Up` / `Down`, `W` / `S`, `J` / `K`, or `+` / `-`: adjust volume
- `T`: open the theme picker; arrows preview, `Enter` keeps the preview for this session, and `Escape` restores the prior theme
- `C`: toggle subtitles without pausing playback
- `Q` or `Escape`: quit

Seeking or changing volume during playback restarts audio and video at the selected timestamp to keep them synchronized.

## Subtitles and themes

Embedded text subtitles are selected automatically, preferring the default track, then a forced track, then the first text track. Cues appear in readable rows below the video and follow decoded video timestamps. If no embedded text track exists, Rasterm looks for a same-name `.srt`, `.ass`, `.ssa`, or `.vtt` sidecar. Bitmap subtitle formats such as PGS cannot be shown as terminal text. Use `--subtitle off`, `--subtitle 2` (zero-based embedded track index), or `--subtitle-file .\movie.en.srt` to choose subtitle behavior.

**One Dark** is the default theme. Other palettes are Catppuccin Mocha, Dracula, Everforest Dark Medium, Gruvbox Dark Medium, Kanagawa Wave, Nord Dark, Rose Pine, Solarized Dark, and Tokyo Night. Select one at launch with `--theme "Solarized Dark"` or preview and switch during playback with `T`. Themes color the terminal interface; the video retains its original colors.

Side-by-side 3D media uses the left eye when detected automatically. For files without stereo metadata, select `--stereo left` or `--stereo right`; use `--stereo off` to keep both views visible. Other useful options include `--fps 30`, `--density standard` for half-block rendering, and `--no-color` for grayscale characters.

## Development

The Python package is in `src/ascii_video_player/`. Install it into the active environment with `python -m pip install -e .`; this provides both `rasterm` and the compatibility alias `ascii-video`. Windows environment setup is in `scripts/setup-environment.ps1`. No test suite, formatter, or linter is configured yet.

## Future direction

Native terminal-image playback is a future investigation, not an implemented feature. Look for a cross-terminal library or protocol abstraction before considering terminal-specific support for Kitty, Windows Terminal, WezTerm, or other emulators. Keep the current text renderer as the portable fallback.

## License

MIT. See [LICENSE](LICENSE).
