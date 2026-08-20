# Dial — setup on your Linux box

This replaces the SSH + Termius + VLC flow with one page: type a song, it
plays in the browser. It reuses `yt-dlp` and writes to the same
`~/stream/now.mp3` your existing `musicstream.service` already serves, so
you can run this side by side with (or instead of) that service.

## 1. Copy the files over

From your Mac/phone/wherever this was generated, get the `musicstream_web/`
folder onto the Linux machine, e.g. via `scp`:

```bash
scp -r musicstream_web vivrz@100.120.179.87:~/
```

## 2. Install dependencies

SSH into the machine (`ssh vivrz@100.120.179.87`), then:

```bash
cd ~/musicstream_web
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
deactivate
```

`yt-dlp` and `ffmpeg` should already be installed from the earlier setup —
this app shells out to the same `yt-dlp` binary your `~/bin/play` script
uses.

## 3. Test it manually first

```bash
cd ~/musicstream_web
source venv/bin/activate
python3 app.py
```

From your phone (on the same Tailscale network), open:

```
http://100.120.179.87:8080
```

Type a song name, hit Play. It should download via yt-dlp, then
autoplay in the browser once ready — no VLC, no manual refresh.

Try the channel panel too: paste in `UCkO3uAmES7hmFfLOBRgzY_Q` and hit
"Check now" — it fetches the same RSS feed `check_channel` uses and
shows the latest video.

If that all works, `Ctrl+C` to stop it and move to the service step.

## 4. Install as a systemd service (so it survives reboots/logout)

```bash
sed -i "s#/home/vivrz#$HOME#g" ~/musicstream_web/musicstream-web.service
sed -i "s#User=vivrz#User=$USER#g" ~/musicstream_web/musicstream-web.service
sudo cp ~/musicstream_web/musicstream-web.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now musicstream-web.service
sudo systemctl status musicstream-web.service
```

(The `sed` lines just make sure the paths/user in the service file match
your actual username — adjust manually if your username isn't `vivrz`.)

## 5. Open the firewall port if needed

If you have `ufw` active:

```bash
sudo ufw allow 8080/tcp
```

Tailscale traffic is already private to your tailnet, so this is safe to
leave open — nothing outside your Tailscale devices can reach port 8080.

## 6. Use it

From any device on your Tailscale network (phone, laptop, etc.), just
open a browser to:

```
http://100.120.179.87:8080
```

Bookmark it or add it to your phone's home screen — it'll behave like a
lightweight app.

## What this does NOT change

- The machine still needs to be powered on and reachable (same limitation
  as before — sleep is masked, but a full shutdown takes it offline).
- Still needs some connectivity (Tailscale/Wi-Fi/mobile data) end to end.
- Your existing `musicstream.service`, `~/bin/play`, and
  `~/bin/check_channel` + cron setup are untouched — this just adds a
  browser UI on top. You can keep or drop the old SSH+VLC workflow as a
  fallback.

## Next steps you might want later

- **Local caching**: keep downloaded files in a `~/stream/cache/` folder
  keyed by search query, so repeat plays skip the download.
- **Queue**: instead of overwriting `now.mp3`, download to a numbered
  file and advance through a playlist automatically.
- **Auto-check channels**: wire the existing cron job's ntfy push into
  this UI too, e.g. a small `/api/channel/subscribed` list that polls
  every 15 min server-side and shows a live badge instead of requiring
  a manual "Check now" click.
