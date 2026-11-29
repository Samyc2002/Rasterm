# Repository Guidelines

## Project Structure

The Python package is in `src/ascii_video_player/`; `cli.py` contains playback and terminal UI logic, while `themes.py` defines palettes. `pyproject.toml` defines the Rasterm package and CLI aliases. Environment setup is in `scripts/setup-environment.ps1` (Windows) and `scripts/setup-environment.sh` (Linux/macOS). `scripts/package_entry.py` is the PyInstaller entry point. Release automation lives in `.github/workflows/build-release.yml`.

## Development Setup

Use Python 3.10 or newer and FFmpeg, FFprobe, and FFplay. On Windows, run `Set-ExecutionPolicy -Scope Process Bypass` then `./scripts/setup-environment.ps1`; on Linux/macOS run `./scripts/setup-environment.sh`. Activate with the platform's `.venv` activation script and use `rasterm path/to/file.mkv`. Install editable with `python -m pip install -e .`. The setup scripts install the FFmpeg tools through a verified local archive on Windows or the system package manager on Linux/macOS; Python itself must already be installed.

## Build and Release

GitHub Actions builds Windows x64, Linux x64, macOS Intel, and macOS arm64 packages. Pushes to `main` create nightly prereleases; version tags such as `v0.1.0` create stable releases and include generated WinGet manifests. Keep the tag version equal to `pyproject.toml`. Release executables bundle Python, not FFmpeg; keep runtime requirements documented.

## Coding Style

Use four spaces for Python indentation, descriptive `snake_case` names, and `UPPER_CASE` module constants. Keep media probing, playback, rendering, themes, and CLI concerns separable. Document new user commands in both `README.md` and this file. Keep downloaded tools, generated packages, virtual environments, and local media out of source control.

## Testing

No test suite, formatter, or linter is configured. Do not commit copyrighted media; use small synthetic fixtures if tests are introduced. Build changes should preserve the CLI entry points `rasterm` and `ascii-video`.

## Commits and Pull Requests

Use short imperative commit subjects, such as `Add Linux setup script`. Pull requests should describe user-visible changes and validation performed; include terminal screenshots or a short recording for visual changes.

## Future Rendering Work

Native terminal-image playback remains a future investigation. Prefer a cross-terminal abstraction and retain text rendering as the portable fallback.
