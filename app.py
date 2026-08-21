"""
Personal Jukebox — web UI around the existing yt-dlp + ffmpeg setup.

Replaces the SSH + Termius + VLC workflow with a single browser page:
type a song name, it downloads via yt-dlp into ~/stream/now.mp3 (same
file your musicstream.service already serves) and plays it inline.

Run directly for testing:
    python3 app.py
Or install as a systemd service — see SETUP.md.
"""

import json
import os
import random
import re
import shutil
import threading
import subprocess
from datetime import datetime, timezone
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder="static", static_url_path="")

STREAM_DIR = os.path.expanduser("~/stream")
NOW_FILE = os.path.join(STREAM_DIR, "now.mp3")
NOW_ART = os.path.join(STREAM_DIR, "now.jpg")
NOW_VIDEO = os.path.join(STREAM_DIR, "now.mp4")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_FILE = os.path.join(BASE_DIR, "history.json")

YTDLP = os.environ.get("YTDLP_PATH") or shutil.which("yt-dlp") or "/home/vivrz/.local/bin/yt-dlp"

HISTORY_MAX = 6

TITLE_CLEAN_RE = re.compile(
    r"\s*[\(\[（【][^)\]）】]*(?:official|video|audio|lyrics?|remaster(?:ed)?|\b4k\b|\bhd\b|music\s+video)[^)\]）】]*[\)\]）】]",
    re.IGNORECASE,
)


def _clean_title(raw: str) -> str:
    title = TITLE_CLEAN_RE.sub("", raw)
    title = re.sub(r"\s{2,}", " ", title).strip().strip(" -|—")
    return title or raw

STATE_LOCK = threading.Lock()
STATE = {"status": "idle", "query": None, "title": None, "error": None}


def _set_state(**kwargs):
    with STATE_LOCK:
        STATE.update(kwargs)


def _record_play(query: str, title: str, video_id: str | None = None):
    entry = {
        "query": query,
        "title": title,
        "played_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if video_id:
        entry["video_id"] = video_id
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            plays = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        plays = []
    plays.append(entry)
    plays = plays[-HISTORY_MAX:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(plays, f, indent=2)


def _download_song(query: str, video_id: str | None = None):
    _set_state(status="downloading", query=query, error=None, title=None)
    try:
        os.makedirs(STREAM_DIR, exist_ok=True)
        for f in (NOW_FILE, NOW_ART, NOW_VIDEO):
            if os.path.exists(f):
                os.remove(f)

        source = (
            f"https://www.youtube.com/watch?v={video_id}"
            if video_id else f"ytsearch1:{query}"
        )
        cmd = [
            YTDLP,
            "-f", "bestvideo[height<=360]+bestaudio/best[height<=360]",
            source,
            "--merge-output-format", "mp4",
            "--force-overwrites",
            "-o", os.path.join(STREAM_DIR, "now.%(ext)s"),
            "--print", "id",
            "--print", "title",
            "--no-simulate",
            "--no-playlist",
            "--write-thumbnail",
            "--convert-thumbnails", "jpg",
            "-v",
        ]

        import time
        result = None
        for attempt in range(1, 6):
            if attempt > 1:
                time.sleep(2)
            print(f"[dial] attempt {attempt}: {' '.join(cmd)}", flush=True)
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            print(f"[dial] returncode: {result.returncode}", flush=True)
            print(f"[dial] stdout:\n{result.stdout}", flush=True)
            print(f"[dial] stderr:\n{result.stderr}", flush=True)
            print(f"[dial] file exists after run: {os.path.exists(NOW_VIDEO)}", flush=True)

            if result.returncode == 0 and os.path.exists(NOW_VIDEO):
                break
            print(f"[dial] attempt {attempt} failed, retrying...", flush=True)

        if result.returncode != 0 or not os.path.exists(NOW_VIDEO):
            err = (result.stderr or "").strip().splitlines()
            raise RuntimeError(err[-1] if err else "yt-dlp failed with no error output after 5 attempts")

        extract = subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", NOW_VIDEO,
                "-vn", "-acodec", "libmp3lame", "-q:a", "5",
                NOW_FILE,
            ],
            capture_output=True, text=True, timeout=180,
        )
        if extract.returncode != 0 or not os.path.exists(NOW_FILE):
            raise RuntimeError("ffmpeg audio extraction failed: " + (extract.stderr or "").strip()[-300:])

        title_lines = [l for l in (result.stdout or "").strip().splitlines() if l.strip()]
        title = title_lines[-1] if title_lines else query
        dl_id = next(
            (l for l in title_lines if re.fullmatch(r"[A-Za-z0-9_-]{11}", l.strip())),
            video_id,
        )

        _record_play(query, _clean_title(title), dl_id)
        _set_state(status="ready", title=title, error=None)
    except subprocess.TimeoutExpired:
        _set_state(status="error", error="Download timed out after 180s")
    except Exception as e:
        _set_state(status="error", error=str(e))


def _read_history():
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _resolve_video_id(query: str) -> str | None:
    """Find a video id for an old history entry that has none."""
    try:
        out = subprocess.run(
            [YTDLP, "--skip-download", "--no-warnings", "--print", "id", f"ytsearch1:{query}"],
            capture_output=True, text=True, timeout=60,
        )
        for line in (out.stdout or "").splitlines():
            line = line.strip()
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", line):
                return line
    except Exception:
        pass
    return None


def _fetch_mix(seed_id: str):
    """Fetch YouTube's radio mix for a seed video — its 'similar songs'."""
    url = f"https://www.youtube.com/watch?v={seed_id}&list=RD{seed_id}"
    cmd = [
        YTDLP,
        "--flat-playlist",
        "--no-warnings",
        "-I", "1:31",
        "--print", "%(id)s\t%(title)s",
        url,
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if out.returncode != 0:
        raise RuntimeError((out.stderr or "").strip().splitlines()[-1] if (out.stderr or "").strip() else "yt-dlp failed")
    songs, seen = [], set()
    for line in (out.stdout or "").splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2 or not re.fullmatch(r"[A-Za-z0-9_-]{11}", parts[0]):
            continue
        vid, title = parts[0], parts[1].strip()
        if vid in seen or not title:
            continue
        seen.add(vid)
        songs.append({"video_id": vid, "title": title})
    return songs


@app.route("/api/next", methods=["POST"])
def next_song():
    plays = _read_history()
    if not plays:
        return jsonify({"error": "Play something first — I need a song to base the next one on"}), 400

    seed = next((e for e in reversed(plays) if e.get("video_id")), None)
    if seed is None:
        seed_id = _resolve_video_id(plays[-1]["query"])
        seed_title = plays[-1].get("title") or plays[-1]["query"]
    else:
        seed_id = seed["video_id"]
        seed_title = seed.get("title") or seed["query"]
    if not seed_id:
        return jsonify({"error": "Couldn't find the last played song on YouTube"}), 502

    try:
        mix = _fetch_mix(seed_id)
    except Exception as e:
        return jsonify({"error": f"Could not fetch similar songs: {e}"}), 502
    if not mix:
        return jsonify({"error": "No similar songs found for the last track"}), 502

    played_titles = {(e.get("title") or "").lower() for e in plays}
    candidates = [
        s for s in mix
        if s["video_id"] != seed_id and s["title"].lower() not in played_titles
    ]
    pool = candidates[:25] or mix[1:25] or mix
    pick = random.choice(pool)

    threading.Thread(target=_download_song, args=(pick["title"], pick["video_id"]), daemon=True).start()
    return jsonify({"status": "downloading", "title": pick["title"], "based_on": seed_title})


@app.route("/api/play", methods=["POST"])
def play():
    data = request.get_json(force=True, silent=True) or {}
    query = (data.get("song") or "").strip()
    if not query:
        return jsonify({"error": "Song name is required"}), 400

    threading.Thread(target=_download_song, args=(query,), daemon=True).start()
    return jsonify({"status": "downloading", "query": query})


@app.route("/api/status")
def status():
    with STATE_LOCK:
        return jsonify(dict(STATE))


@app.route("/stream/now.mp3")
def stream_now():
    if not os.path.exists(NOW_FILE):
        return jsonify({"error": "No track downloaded yet"}), 404
    resp = send_from_directory(STREAM_DIR, "now.mp3", conditional=True)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/stream/now.jpg")
def stream_art():
    if not os.path.exists(NOW_ART):
        return jsonify({"error": "No artwork yet"}), 404
    resp = send_from_directory(STREAM_DIR, "now.jpg", conditional=True)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/stream/now.mp4")
def stream_video():
    if not os.path.exists(NOW_VIDEO):
        return jsonify({"error": "No video yet"}), 404
    resp = send_from_directory(STREAM_DIR, "now.mp4", conditional=True)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/")
def index():
    resp = send_from_directory(app.static_folder, "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


if __name__ == "__main__":
    os.makedirs(STREAM_DIR, exist_ok=True)
    app.run(host="0.0.0.0", port=8080)
