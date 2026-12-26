#!/usr/bin/env bash
set -euo pipefail

usage="Usage: ./clips.sh [VIDEO_FILE_OR_LINK [NAME]]
       ./clips.sh --editor [PORT]
With no video, only installs what is needed. --editor opens the videos already cut."

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  echo "$usage"
  exit 0
fi

if [[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 && "$(sysctl -n hw.optional.arm64 2>/dev/null)" != 1 ]]; then
  echo "This needs a Mac with an Apple chip: the player and ball models no longer support Intel Macs." >&2
  exit 1
fi

editor_port=""
if [[ "${1:-}" == "--editor" ]]; then
  editor_port="${2:-8765}"
  set --
fi
source_video="${1:-}"
name="${2:-}"
is_link=false
if [[ "$source_video" == http://* || "$source_video" == https://* ]]; then
  is_link=true
elif [[ -n "$source_video" ]]; then
  if [[ ! -f "$source_video" ]]; then
    echo "No video file at $source_video" >&2
    exit 1
  fi
  source_video="$(cd "$(dirname "$source_video")" && pwd)/$(basename "$source_video")"
fi

cd "$(dirname "${BASH_SOURCE[0]}")"
export PATH="$PATH:$HOME/.local/bin"

have() {
  command -v "$1" >/dev/null 2>&1
}

install_system_package() {
  echo "Installing $1"
  if have brew; then
    brew install "$1"
  elif have apt-get; then
    local as_root=""
    if [[ "$(id -u)" != 0 ]]; then as_root="sudo"; fi
    $as_root apt-get update -q
    $as_root apt-get install -y -q "$1"
  else
    echo "Please install $1 yourself, then run this again. On a Mac, install Homebrew first: https://brew.sh" >&2
    exit 1
  fi
}

if ! have uv; then
  echo "Installing uv"
  if have brew; then
    brew install uv
  else
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi
fi
if ! have ffmpeg || ! have ffprobe; then
  install_system_package ffmpeg
fi
if ! have yt-dlp; then
  echo "Installing yt-dlp"
  uv tool install yt-dlp
fi

echo "Installing the app (the first time takes a while)"
uv sync --inexact --extra tracking
uv run --extra tracking open-volleyball-weights

if [[ -n "$editor_port" ]]; then
  exec uv run --extra tracking open-volleyball --library work --port "$editor_port"
fi

if [[ -z "$source_video" ]]; then
  echo "Ready. Cut a video with: ./clips.sh path/to/match.mp4"
  exit 0
fi

if [[ -z "$name" ]]; then
  name="$(uv run --extra tracking python -c 'import sys; from vball_footage.add_video import folder_name_for; print(folder_name_for(sys.argv[1]))' "$source_video")"
fi
work_dir="work/$name"
clips="$PWD/$work_dir/review/kept_spans.mp4"

if [[ -f "$work_dir/review/spans.json" ]]; then
  echo "$work_dir is already cut, and cutting again would replace any fixes made to it."
  echo "Its clips: $clips"
  echo "To check or fix them: $PWD/clips.sh --editor"
  echo "For a fresh cut, give another name: ./clips.sh VIDEO NAME"
  exit 0
fi

if [[ "$is_link" == true ]]; then
  echo "Downloading and cutting. Only use videos you have the right to download."
fi
uv run --extra tracking open-volleyball "$source_video" --work-dir "$work_dir"

echo
echo "Rallies only: $clips"
echo "To check or fix the clips: $PWD/clips.sh --editor"
