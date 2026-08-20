# Dial — personal jukebox

A self-hosted web UI around your existing `yt-dlp` + `ffmpeg` setup. Type a song name, and it downloads the audio to `~/stream/now.mp3` (the same file your `musicstream.service` already streams) and plays it inline in the browser — no SSH, no VLC.

![screenshot of the app](image.png)

## Features

- **Type a song, it plays** — searches YouTube, downloads best audio via `yt-dlp`, converts to MP3 with ffmpeg, and autoplays in the page.
- **Live status dial** — the signature ring animates while fetching, then flips to a play button when the track is ready.
- **Channel watch** — paste a YouTube channel ID and check its RSS feed for new uploads on demand, right from the UI.
- **Tailnet only** — served over your Tailscale network; nothing leaves the tailnet.

## Requirements

- Python 3 + Flask
- `yt-dlp`
- `ffmpeg`
- A Tailscale network (or any network where the box is reachable)

## Quick start

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

Then open `http://<box-ip>:8080` from any device on your network.

For a permanent install that survives reboots and logouts, see [SETUP.md](SETUP.md) — it covers the systemd service and firewall steps.

## How it works

- `app.py` runs a small Flask server with three endpoints:
  - `POST /api/play` — kicks off a background `yt-dlp` download for a search query.
  - `GET /api/status` — the UI polls this to track download progress.
  - `GET /stream/now.mp3` — streams the downloaded track with conditional requests.
  - `POST /api/channel/check` — fetches a channel's YouTube RSS feed and reports the latest video.
- `static/index.html` is the single-page UI (vanilla JS, no build step).

## API

| Method | Endpoint                 | Description                                          |
| ------ | ------------------------ | ---------------------------------------------------- |
| POST   | `/api/play`              | `{"song": "Fleetwood Mac — Dreams"}` starts a download |
| GET    | `/api/status`            | `{"status": "idle\|downloading\|ready\|error", ...}` |
| GET    | `/stream/now.mp3`        | Streams the current track (404 if none)              |
| POST   | `/api/channel/check`     | `{"channel_id": "UC…"}` checks for new uploads        |

## License

Private use — this is a personal tool, not a distributable product.