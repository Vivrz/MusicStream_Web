"""
Personal Jukebox — web UI around the existing yt-dlp + ffmpeg setup.

Replaces the SSH + Termius + VLC workflow with a single browser page:
type a song name, it downloads via yt-dlp into ~/stream/now.mp3 (same
file your musicstream.service already serves) and plays it inline.

Also exposes an on-demand channel-upload check using the same RSS
approach as ~/bin/check_channel, so you can check from the UI instead
of only via cron/ntfy.

Run directly for testing:
    python3 app.py
Or install as a systemd service — see SETUP.md.
"""

import os
import re
import threading
import subprocess
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder="static", static_url_path="")

STREAM_DIR = os.path.expanduser("~/stream")
NOW_FILE_BASENAME = "now"  # yt-dlp writes now.mp3 after -x --audio-format mp3
NOW_FILE = os.path.join(STREAM_DIR, "now.mp3")

STATE_LOCK = threading.Lock()
STATE = {"status": "idle", "query": None, "title": None, "error": None}

CHANNEL_LOCK = threading.Lock()
CHANNEL_LAST_SEEN = {}  # channel_id -> last video link seen this server run


def _set_state(**kwargs):
    with STATE_LOCK:
        STATE.update(kwargs)


def _download_song(query: str):
    _set_state(status="downloading", query=query, error=None, title=None)
    try:
        os.makedirs(STREAM_DIR, exist_ok=True)
        if os.path.exists(NOW_FILE):
            os.remove(NOW_FILE)

        cmd = [
            "yt-dlp",
            "-f", "bestaudio",
            f"ytsearch1:{query}",
            "-x", "--audio-format", "mp3",
            "--force-overwrites",
            "-o", os.path.join(STREAM_DIR, f"{NOW_FILE_BASENAME}.%(ext)s"),
            "--print", "title",
            "--no-simulate",
            "--no-playlist",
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
            print(f"[dial] file exists after run: {os.path.exists(NOW_FILE)}", flush=True)

            if result.returncode == 0 and os.path.exists(NOW_FILE):
                break
            print(f"[dial] attempt {attempt} failed, retrying...", flush=True)

        if result.returncode != 0 or not os.path.exists(NOW_FILE):
            err = (result.stderr or "").strip().splitlines()
            raise RuntimeError(err[-1] if err else "yt-dlp failed with no error output after 3 attempts")

        title_lines = [l for l in (result.stdout or "").strip().splitlines() if l.strip()]
        title = title_lines[-1] if title_lines else query

        _set_state(status="ready", title=title, error=None)
    except subprocess.TimeoutExpired:
        _set_state(status="error", error="Download timed out after 180s")
    except Exception as e:
        _set_state(status="error", error=str(e))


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


ENTRY_RE = re.compile(
    r"<entry>.*?<title>(?P<title>.*?)</title>.*?"
    r"<link rel=\"alternate\" href=\"(?P<link>.*?)\"\s*/>",
    re.S,
)


@app.route("/api/channel/check", methods=["POST"])
def channel_check():
    import urllib.request
    import urllib.error

    data = request.get_json(force=True, silent=True) or {}
    channel_id = (data.get("channel_id") or "").strip()
    if not channel_id:
        return jsonify({"error": "Channel ID is required"}), 400

    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            body = r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return jsonify({"error": f"Feed request failed ({e.code})"}), 502
    except Exception as e:
        return jsonify({"error": str(e)}), 502

    match = ENTRY_RE.search(body)
    if not match:
        return jsonify({"error": "Could not find any videos for that channel ID"}), 404

    latest_title = match.group("title").strip()
    latest_link = match.group("link").strip()

    with CHANNEL_LOCK:
        prev = CHANNEL_LAST_SEEN.get(channel_id)
        is_new = prev is not None and prev != latest_link
        CHANNEL_LAST_SEEN[channel_id] = latest_link

    return jsonify({
        "title": latest_title,
        "link": latest_link,
        "is_new": is_new,
        "first_check": prev is None,
    })


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


if __name__ == "__main__":
    os.makedirs(STREAM_DIR, exist_ok=True)
    app.run(host="0.0.0.0", port=8080)
