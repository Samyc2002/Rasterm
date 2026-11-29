# Rasterm

Rasterm is a terminal media player that renders video as colorful block art, with synchronized subtitles, playback controls, and customizable themes. FFmpeg handles decoding, so supported media formats depend on the FFmpeg build installed on your system.

## Requirements

- Python 3.10 or newer
- FFmpeg, FFprobe, and FFplay on `PATH`
- A modern terminal with ANSI true-color support

The default 60 FPS is a maximum; output is also limited by the source frame rate and terminal rendering speed. Rasterm drops stale frames when rendering falls behind to stay close to the audio timeline. The terminal size is read at startup, so restart playback after resizing the terminal.

## Install and run

Run `rasterm` with no arguments to open the interactive media browser in the current directory. Browse with the arrow keys, press Enter on a file, adjust playback options, and choose **Start playback**. Use Backspace to go to the parent folder, `.` to show or hide hidden entries, and Escape to return or quit. `rasterm path/to/file.mkv` continues to start playback directly.


The setup scripts install FFmpeg through the platform package manager when needed and install Rasterm into a local `.venv`. They do not install Python. On Windows, the PowerShell script downloads a pinned FFmpeg essentials archive, checks its SHA-256 checksum, stores it in ignored `.tools/`, and adds its bin directory to the user `PATH`. On Linux and macOS, the shell script uses the available system package manager (apt, dnf, pacman, zypper, apk, or Homebrew); it may use `sudo`. Fedora may require enabling a repository that provides FFmpeg before running setup.

Windows PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup-environment.ps1
.\.venv\Scripts\Activate.ps1
rasterm .\path\to\movie.mkv
```

Linux or macOS:

```bash
./scripts/setup-environment.sh
source .venv/bin/activate
rasterm /path/to/movie.mkv
```

The `ascii-video` command remains as a compatibility alias. Run `rasterm --help` for all options. The interactive launcher lets you change frame rate, color rendering, stereo view, pixel density, theme, and subtitle mode before playback.

## Playback controls

- `Space` or `P`: pause or resume
- `Left` / `Right`, `A` / `D`, or `H` / `L`: seek 10 seconds
- `Up` / `Down`, `W` / `S`, `J` / `K`, or `+` / `-`: adjust volume
- `T`: preview themes; `Enter` keeps the selection for the session, `Escape` restores the prior theme
- `C`: toggle subtitles without pausing playback
- `Q` or `Escape`: quit

Seeking or changing volume during playback restarts audio and video at the selected timestamp to keep them synchronized.

## Subtitles and themes

Embedded text subtitles are selected automatically, preferring the default track, then a forced track, then the first text track. Cues appear below the video and follow decoded video timestamps. If no embedded text track exists, Rasterm looks for a same-name `.srt`, `.ass`, `.ssa`, or `.vtt` sidecar. Bitmap subtitle formats such as PGS cannot be shown as terminal text. Use `--subtitle off`, `--subtitle 2` (zero-based embedded track index), or `--subtitle-file PATH`.

**One Dark** is the default theme. Other palettes include Catppuccin Mocha, Dracula, Everforest Dark Medium, Gruvbox Dark Medium, Kanagawa Wave, Nord Dark, Rose Pine, Solarized Dark, and Tokyo Night. Select one at launch with `--theme "Solarized Dark"` or preview and switch during playback with `T`.

Side-by-side 3D media uses the left eye when detected automatically. Select `--stereo left` or `--stereo right` for files without stereo metadata, or `--stereo off` to keep both views. Other options include `--fps 30`, `--density standard`, and `--no-color`.

## Builds and releases

GitHub Actions builds a Windows x64 executable and portable ZIP, a Linux x64 tarball and Debian package, and macOS Intel and Apple Silicon tarballs. The executables bundle Python but rely on a separately installed FFmpeg build. A push to `main` publishes a nightly prerelease; pushes to other branches and pull requests build downloadable workflow artifacts. Push a version tag matching `pyproject.toml` (for example, `v0.1.0`) to publish a stable release. Each release includes the three generated WinGet manifest files and a ZIP bundle for the Windows portable package. The manifest declares Gyan FFmpeg as a WinGet dependency; manually downloaded executables still need FFmpeg tools installed and available on PATH. The Debian package declares FFmpeg as a package dependency.

Windows Package Manager support is prepared by the release workflow: versioned releases include a generated WinGet manifest bundle. Publishing to the community WinGet source still requires submitting that bundle to Microsoft’s `winget-pkgs` repository; attaching it to a GitHub Release does not register it automatically.

A macOS `.app` or Linux AppImage is not produced: Rasterm is a terminal CLI, so platform-native command-line archives and a Debian package are the appropriate formats.

## Development

Install the Python package into the active environment with `python -m pip install -e .`. The package source is in `src/ascii_video_player/`; setup scripts are in `scripts/`. No test suite, formatter, or linter is configured yet. Release maintainers can follow the [release and WinGet submission checklist](docs/releasing.md).

## Future direction

Native terminal-image playback is a future investigation, not an implemented feature. Look for a cross-terminal library or protocol abstraction before considering terminal-specific support. Keep the current text renderer as the portable fallback.

## License

MIT. See [LICENSE](LICENSE).
