#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Xiaohongshu / RedNote audio transcription.

Downloads the audio track from a Xiaohongshu video with yt-dlp,
saves an MP3 copy, then transcribes it with the existing Alibaba Cloud ASR CLI.
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

APP_NAME = "asr-xhs"

XHS_HOSTS = {
    "xiaohongshu.com",
    "www.xiaohongshu.com",
    "xhslink.com",
    "www.xhslink.com",
    "rednote.com",
    "www.rednote.com",
}


def check_xhs_url(url):
    """Return True for supported Xiaohongshu / RedNote URL hosts."""
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
        return parsed.scheme in ("http", "https") and host in XHS_HOSTS
    except Exception:
        return False

def extract_xhs_url(text):
    """Extract a supported Xiaohongshu URL from a share message."""
    candidates = re.findall(r"https?://[^\s<>\"']+", text)

    for url in candidates:
        url = url.rstrip(".,，。！？!?;；:：)]}）】")

        if check_xhs_url(url):
            return url

    return ""


def print_error(message):
    print(f"\n[ERROR] {message}", file=sys.stderr)


def download_audio(url, workdir, cookies_from_browser=None):
    """Download the video's audio track and convert it to MP3."""
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        raise RuntimeError(
            "yt-dlp was not found.\n"
            "Install it with: brew install yt-dlp\n"
            "Or: python3 -m pip install --upgrade yt-dlp"
        )

    output_template = str(workdir / "%(title).180B [%(id)s].%(ext)s")
    command = [
        ytdlp,
        "--no-playlist",
        "--extract-audio",
        "--audio-format", "mp3",
        "--audio-quality", "5",
        "--output", output_template,
        "--print", "after_move:filepath",
    ]

    if cookies_from_browser:
        command.extend(["--cookies-from-browser", cookies_from_browser])

    command.append(url)

    print("\n[1/3] Downloading Xiaohongshu audio...")
    print("Please wait. The time required depends on the video length.")

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    if result.returncode != 0:
        details = result.stderr.strip() or "Unknown yt-dlp error."
        hint = (
            "\n\nIf the post is accessible in your browser but downloading fails, "
            "try again with --cookies-from-browser chrome (or safari/firefox). "
            "Do not share browser cookies or login credentials."
        )
        raise RuntimeError("Xiaohongshu audio download failed.\n\n" + details + hint)

    possible_paths = [
        Path(line.strip().strip('"')).expanduser()
        for line in result.stdout.splitlines()
        if line.strip()
    ]
    audio_path = next(
        (path for path in reversed(possible_paths) if path.is_file()),
        None,
    )

    if audio_path is None:
        mp3_files = list(workdir.glob("*.mp3"))
        if mp3_files:
            audio_path = mp3_files[0]

    if audio_path is None or not audio_path.is_file():
        raise RuntimeError(
            "Download finished, but the MP3 audio file could not be found."
        )
    if audio_path.stat().st_size == 0:
        raise RuntimeError("The downloaded MP3 file is empty.")

    print(f"\nAudio downloaded: {audio_path.name}")
    return audio_path


def transcribe_audio(audio_path, output_path, timestamps=False, no_speakers=False):
    """Run the existing ASR CLI."""
    asr_command = shutil.which("asr")
    if not asr_command:
        raise RuntimeError(
            "The existing 'asr' command was not found.\n"
            "Check the audio-transcribe-cli-mcp installation.\n"
            "Test it with: asr --help"
        )

    command = [asr_command, str(audio_path), "--out", str(output_path)]
    if timestamps:
        command.append("--timestamps")
    if no_speakers:
        command.append("--no-speakers")

    print("\n[2/3] Sending audio to Alibaba Cloud Bailian ASR...")
    print("Speaker diarization:", "disabled" if no_speakers else "enabled")
    print("Sentence timestamps:", "enabled" if timestamps else "disabled")

    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"ASR transcription failed (exit code {result.returncode}). "
            f"The MP3 has been preserved at: {audio_path}"
        )

    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(
            "ASR finished, but the output text file was missing or empty. "
            f"The MP3 has been preserved at: {audio_path}"
        )

    print("\n[3/3] Transcription completed.")
    print(f"Transcript: {output_path}")


def build_parser():
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description=(
            "Download audio from a Xiaohongshu / RedNote video, save it as MP3, "
            "and transcribe it using Alibaba Cloud Bailian ASR."
        ),
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "Examples:\n"
            '  asr-xhs "https://www.xiaohongshu.com/discovery/item/VIDEO_ID?..."\n'
            '  asr-xhs "URL" --out coffee.txt\n'
            '  asr-xhs "URL" --timestamps\n'
            '  asr-xhs "URL" --cookies-from-browser chrome\n'
        ),
    )
    parser.add_argument("url", help="Xiaohongshu / RedNote video URL")
    parser.add_argument("--out", help="Output transcript file path", default=None)
    parser.add_argument(
        "--timestamps", action="store_true",
        help="Include sentence-level timestamps",
    )
    parser.add_argument(
        "--no-speakers", action="store_true",
        help="Disable speaker diarization",
    )
    parser.add_argument(
        "--cookies-from-browser",
        choices=("chrome", "safari", "firefox", "edge", "brave", "chromium"),
        metavar="BROWSER",
        help=(
            "Read browser cookies if Xiaohongshu requires a browser session "
            "(e.g. chrome or safari)"
        ),
    )
    return parser


def main():
    args = build_parser().parse_args()
    url = extract_xhs_url(args.url)

    if not check_xhs_url(url):
        print_error(
            "Invalid Xiaohongshu / RedNote URL.\n"
            "Please provide a link from xiaohongshu.com, xhslink.com, or rednote.com."
        )
        return 1

    for executable in ("ffmpeg", "ffprobe", "asr"):
        if not shutil.which(executable):
            print_error(
                f"{executable} was not found. "
                "Please install/check the required component first."
            )
            return 1

    try:
        with tempfile.TemporaryDirectory(prefix="asr-xhs-") as temp_dir:
            workdir = Path(temp_dir)

            # Download first; the MP3 will be copied out before transcription.
            downloaded_audio = download_audio(
                url, workdir, args.cookies_from_browser
            )

            if args.out:
                output_path = Path(args.out).expanduser().resolve()
            else:
                output_path = (Path.cwd() / f"{downloaded_audio.stem}.txt").resolve()

            if not output_path.parent.is_dir():
                raise RuntimeError(
                    "Output directory does not exist:\n"
                    f"{output_path.parent}"
                )

            saved_audio = output_path.with_suffix(".mp3")
            if saved_audio.resolve() == downloaded_audio.resolve():
                raise RuntimeError("MP3 output path unexpectedly points to temporary storage.")

            # Preserve MP3 before ASR, so it remains available even if ASR fails.
            shutil.copy2(downloaded_audio, saved_audio)
            print(f"\nMP3 saved: {saved_audio}")

            transcribe_audio(
                audio_path=saved_audio,
                output_path=output_path,
                timestamps=args.timestamps,
                no_speakers=args.no_speakers,
            )

        print("\n======================================")
        print(" Xiaohongshu transcription successful!")
        print("======================================")
        print(f"Audio: {saved_audio}")
        print(f"Text:  {output_path}")
        return 0

    except KeyboardInterrupt:
        print_error("Operation cancelled by user.")
        return 130
    except Exception as exc:
        print_error(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
