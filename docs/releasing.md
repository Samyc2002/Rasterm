# Releases and WinGet Submission

## Create a Rasterm release

1. Update `version` under `[project]` in `pyproject.toml` and commit the release changes.
2. Push the commit to `main` for an automated nightly prerelease, or create and push a matching stable tag (for example, `v0.1.1`). Stable tags must exactly match the project version.
3. In GitHub Actions, confirm the **Build and release Rasterm** workflow succeeds on all four targets. The workflow publishes the GitHub Release and generated WinGet manifest ZIP.
4. Inspect the release assets. Windows provides `rasterm.exe` and `rasterm-windows-x64.zip`; Linux and macOS have portable archives, and Linux also has a Debian package. FFmpeg is a separate runtime dependency.

## Submit to the community WinGet source

1. Download and extract `rasterm-winget-manifest.zip` from the stable GitHub Release. It contains the version, installer, and default-locale YAML files.
2. Validate the extracted directory with `winget validate --manifest <directory>`. Resolve validation errors before submitting. A notice that the `Gyan.FFmpeg` dependency was not validated can be informational if validation succeeds.
3. Clone your fork of `microsoft/winget-pkgs`, create a topic branch, and place the three YAML files under the community manifest path for `S/Samyc2002/Rasterm/<version>/`.
4. Review the manifest against the release: package identifier, version, installer URL, SHA-256, dependency, publisher, license, and descriptions must match. The installer URL must point to the stable release asset, not a nightly build.
5. Commit and push the branch to your fork, then open a pull request targeting `microsoft/winget-pkgs`. Address automated validation or reviewer feedback in that PR.

The GitHub Release does not automatically publish Rasterm to the WinGet community catalog. The manifest bundle is prepared for submission; Microsoft’s repository review and merge are still required. For local install testing, use WinGet’s manifest install command against the extracted manifest directory, then verify `Get-Command rasterm -All` resolves the installed portable alias. Remove the test installation when finished.

## Commands for a stable release

After the player and documentation changes are committed, update the project version to match the intended release. For version 0.1.1, commit the version bump, push the release commit to main, then push the matching tag:

```powershell
git add pyproject.toml
git commit -m "Bump version to 0.1.1"
git push origin main
git tag -a v0.1.1 -m "Rasterm 0.1.1"
git push origin v0.1.1
```

The push to `main` starts a nightly build; pushing `v0.1.1` starts the stable release build. Wait for the stable tag workflow to finish, then download its `rasterm-winget-manifest.zip` asset. Validate and test that extracted manifest before opening the WinGet pull request. If the release commit is on a branch other than `main`, merge it to `main` before tagging. Do not reuse a tag that already exists; correct the version or create a new patch version instead.
