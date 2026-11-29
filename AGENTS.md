# Repository Guidelines

## Project Structure & Module Organization

The Python package is in `src/ascii_video_player/`; the CLI and playback pipeline are in `cli.py`, and named interface palettes live in `themes.py`. Project metadata and the `rasterm` / `ascii-video` entry points are in `pyproject.toml`. Windows environment setup is in `scripts/setup-environment.ps1`. User-facing setup and runtime requirements belong in `README.md`. Keep `.tools/`, generated output, virtual environments, and local media out of source control.

## Build, Test, and Development Commands

On Windows, run `Set-ExecutionPolicy -Scope Process Bypass` then `./scripts/setup-environment.ps1` to create `.venv`, CLI launchers, and local FFmpeg tools. Activate with `.\.venv\Scripts\Activate.ps1`; run `rasterm path/to/file.mkv` (`ascii-video` remains a compatibility alias). For development, install with `python -m pip install -e .`. The `--fps` option caps output rate; stale frames are dropped rather than queued when rendering lags. Text subtitle cues are extracted by FFmpeg and rendered in two terminal rows below the video, synchronized to FFmpeg frame PTS; prefer the marked default, then forced, then first text track. Matching SRT/ASS/SSA/WebVTT sidecars load when no embedded text track exists. Bitmap subtitle images cannot be shown as readable terminal text. `--subtitle off`, `--subtitle N`, and `--subtitle-file PATH` override selection. Playback controls are Space/P, arrows, A/D, H/L, W/S, J/K, +/-, T for the live theme picker, C to toggle subtitles, and Q/Escape. In the picker, arrows preview palettes, Enter keeps one for the current session, and Escape restores the prior palette. Seeking and volume changes restart playback at the selected timestamp when playback is active. There is no test suite, formatter, or linter configured yet.

## Coding Style & Naming Conventions

Use four spaces for Python indentation, descriptive `snake_case` function and variable names, and `UPPER_CASE` module constants. Keep CLI, media probing (including stereo layout), quadrant (the default high-detail renderer), half-block/ASCII rendering, theme palettes, and playback responsibilities separable as the package grows. The video is centered on the selected theme background; dimensions are measured once at startup, so live resize is not supported. Terminal text cells have a fixed block grid; higher pixel resolution requires a terminal graphics protocol. No formatter or linter is configured yet; avoid adding one without documenting its command and configuration.

## Future Rendering Work

Native terminal-image playback is a future investigation only. Prefer a cross-terminal library or protocol abstraction over terminal-specific implementations, and retain text rendering as a portable fallback. Do not introduce a graphics protocol until the project explicitly takes on this work.

## Testing Guidelines

No test framework or test suite is configured yet. When adding tests, use Python `unittest` or document the selected framework, name files `test_*.py`, and keep small synthetic fixtures instead of committing copyrighted media. Cover frame conversion, stream selection, and playback error handling.

## Commit & Pull Request Guidelines

Use short, imperative commit subjects (such as `Add playback controls`). Pull requests should summarize the user-visible change, note validation performed, link related issues, and include terminal screenshots or a short recording for visual changes.

## Security & Configuration

Do not commit credentials, private media, generated frames, or machine-specific paths. Keep local configuration and downloaded FFmpeg tools in ignored paths. The setup script verifies the FFmpeg archive checksum and invokes tools without shell interpolation.
