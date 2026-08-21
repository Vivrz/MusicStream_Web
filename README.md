# Dial — personal jukebox

A self-hosted web UI around your existing `yt-dlp` + `ffmpeg` setup. Type a song name, and it downloads it into `~/stream/` (the same folder your `musicstream.service` already uses), extracts the audio, and plays it inline in the browser — no SSH, no VLC.

![screenshot of the app](image.png)

## Features

- **Type a song, it plays** — searches YouTube, downloads via `yt-dlp`, extracts MP3 with ffmpeg, and autoplays in the page.
- **Autoplay similar** — when a track ends, the jukebox queues a similar song using YouTube's own radio mix for the last played video (no account linking needed). Toggle it on the page.
- **Cover art & ambient video** — the video thumbnail becomes the cover art, and the downloaded video plays muted as a dimmed fullscreen backdrop, kept in sync with playback.
- **Live status dial** — the signature ring animates while fetching, then flips to a play button when the track is ready.
- **Play history** — recent plays are logged to `history.json`.
- **Reachable anywhere** — served on the tailnet at `http://<box-ip>:8080`, and exposed to the internet at [https://dial.vivrz.me](https://dial.vivrz.me) through a Cloudflare Tunnel (no open ports).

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

## Public URL

The jukebox is also reachable from anywhere at **[https://dial.vivrz.me](https://dial.vivrz.me)**:

- The domain `vivrz.me` is registered through **Namecheap**, with DNS hosted on **Cloudflare**.
- A named Cloudflare Tunnel (`dial`) forwards the public hostname to the local Flask server:

  ```bash
  cloudflared tunnel run dial
  ```

  The tunnel config maps `dial.vivrz.me` → `http://localhost:8080`, so no firewall ports need to be opened — outbound-only, traffic is proxied through Cloudflare.

## How it works

- `app.py` runs a small Flask server with these endpoints:
  - `POST /api/play` — kicks off a background `yt-dlp` download for a search query (low-res video ≤360p + thumbnail, retried up to 5×), then ffmpeg extracts the MP3.
  - `GET /api/status` — the UI polls this to track download progress.
  - `POST /api/next` — fetches YouTube's radio mix for the last played video, picks a similar track, and starts downloading it.
  - `GET /stream/now.mp3` — streams the extracted audio with conditional requests.
  - `GET /stream/now.jpg` — the video thumbnail, used as cover art.
  - `GET /stream/now.mp4` — the downloaded video, used as the ambient backdrop.
- `static/index.html` is the single-page UI (vanilla JS, no build step).

## API

| Method | Endpoint            | Description                                            |
| ------ | ------------------- | ------------------------------------------------------ |
| POST   | `/api/play`         | `{"song": "Fleetwood Mac — Dreams"}` starts a download |
| GET    | `/api/status`       | `{"status": "idle\|downloading\|ready\|error", ...}`   |
| POST   | `/api/next`         | `{"status": "downloading", "title": …, "based_on": …}` |
| GET    | `/stream/now.mp3`   | Streams the current track's audio (404 if none)        |
| GET    | `/stream/now.jpg`   | Current track's thumbnail / cover art                  |
| GET    | `/stream/now.mp4`   | Current track's video (ambient backdrop)               |

## License

Private use — this is a personal tool, not a distributable product.