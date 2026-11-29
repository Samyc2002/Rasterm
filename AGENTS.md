# Repository Guidelines

## Project Structure

The Python package lives in `src/ascii_video_player/`. `cli.py` owns probing, FFmpeg playback, terminal rendering, controls, and subtitle timing; `launcher.py` provides the interactive browser and playback options; `themes.py` defines the color palettes. `pyproject.toml` defines package metadata and the `rasterm` / `ascii-video` commands. Setup scripts are in `scripts/`; release builds are in `.github/workflows/build-release.yml`.

## Development Setup

Use Python 3.10+ and FFmpeg, FFprobe, and FFplay on PATH. Windows: run `Set-ExecutionPolicy -Scope Process Bypass`, then `./scripts/setup-environment.ps1`. Linux/macOS: run `./scripts/setup-environment.sh`. Activate the created `.venv`, then run `rasterm` for the interactive browser or `rasterm path/to/media.mkv` for direct playback. For source work, install with `python -m pip install -e .`. Python must be installed beforehand; setup scripts install FFmpeg (and the editable project environment), not Python.

## Coding and Documentation

Use four spaces in Python, descriptive `snake_case` names, and `UPPER_CASE` constants. Keep changes focused and preserve the separation between media probing, rendering, playback, and themes as code grows. Update `README.md` for user-visible behavior and this guide when contributor commands or structure change. Do not commit local media, downloaded tools, virtual environments, or generated release assets.

## Build, Validation, and Tests

GitHub Actions builds Windows x64, Linux x64, macOS Intel, and macOS arm64 artifacts. A push to `main` publishes a nightly prerelease; a `vX.Y.Z` tag publishes a stable release and generated WinGet manifest bundle. The tag must match `pyproject.toml`. Executables bundle Python but require FFmpeg tools separately. No test suite, formatter, or linter is configured; do not claim checks that were not run. If tests are introduced, use small synthetic media fixtures and document the test command here and in the README.

## Commits and Pull Requests

Use short imperative commit subjects (for example, `Add Linux setup script`). Pull requests should explain the user-visible change and validation performed; include a terminal screenshot or short recording for UI changes. Never commit copyrighted media or machine-specific paths.

## Future Rendering Direction

Native terminal-image playback is a future investigation. Prefer a cross-terminal abstraction and keep the current portable text renderer available.
