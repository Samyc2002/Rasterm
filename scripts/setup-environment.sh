#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

run_privileged() {
    if [[ "$(id -u)" -eq 0 ]]; then
        "$@"
    else
        sudo "$@"
    fi
}

python_bin=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null; then
        python_bin="$(command -v "$candidate")"
        break
    fi
done
if [[ -z "$python_bin" ]]; then
    echo "Python 3.10 or newer is required. Install Python and rerun this script." >&2
    exit 1
fi
"$python_bin" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || {
    echo "Python 3.10 or newer is required." >&2
    exit 1
}

install_ffmpeg() {
    if command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null && command -v ffplay >/dev/null; then
        return
    fi

    case "$(uname -s)" in
        Darwin)
            if ! command -v brew >/dev/null; then
                echo "Install Homebrew, then rerun this script: https://brew.sh/" >&2
                exit 1
            fi
            brew install ffmpeg
            ;;
        Linux)
            if command -v apt-get >/dev/null; then
                if command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null && command -v ffplay >/dev/null; then
                    run_privileged apt-get install -y python3-venv python3-pip
                else
                    run_privileged apt-get update
                    run_privileged apt-get install -y ffmpeg python3-venv python3-pip
                fi
            elif command -v dnf >/dev/null; then
                run_privileged dnf install -y ffmpeg python3 python3-pip
            elif command -v pacman >/dev/null; then
                run_privileged pacman -S --needed --noconfirm ffmpeg python python-pip
            elif command -v zypper >/dev/null; then
                run_privileged zypper --non-interactive install ffmpeg python3 python3-pip
            elif command -v apk >/dev/null; then
                run_privileged apk add ffmpeg python3 py3-pip
            else
                echo "Install FFmpeg (ffmpeg, ffprobe, ffplay) with your package manager, then rerun." >&2
                exit 1
            fi
            ;;
        *)
            echo "Unsupported operating system. Install FFmpeg (ffmpeg, ffprobe, ffplay) manually." >&2
            exit 1
            ;;
    esac
}

install_ffmpeg
for tool in ffmpeg ffprobe ffplay; do
    if ! command -v "$tool" >/dev/null; then
        echo "FFmpeg setup completed without $tool on PATH. Install a build that includes all three tools." >&2
        exit 1
    fi
done

"$python_bin" -m venv "$repo_root/.venv"
"$repo_root/.venv/bin/python" -m pip install --no-deps -e "$repo_root"

cat <<'EOF'

Setup complete. Activate the project environment with:
  source .venv/bin/activate
Then play a file with:
  rasterm /path/to/video.mkv
EOF
