# ZOMI // IQ MAXXING

Interactive TikTok LIVE quiz. Viewers answer questions in chat with
`!1`–`!4` or `!a`–`!d`. Scores show on a leaderboard with a **fictional** IQ
range, just for fun. This is not a real IQ test.

## Run it

```bash
# 1) Mock chat: no TikTok connection, test answers come from /control
run_quiz_mock.cmd
# Linux/macOS:
./run_quiz_mock.sh

# 2) Real TikTok chat through your LIVE stream
run_quiz.cmd
# Linux/macOS:
./run_quiz.sh
```

Then open:

- Stream view (OBS browser source, 1080x1920): <http://127.0.0.1:8789/quiz>
- Operator panel: <http://127.0.0.1:8789/control>

No AI model or GPU is needed. The server starts in seconds.

## Setup

```bash
pip install -r requirements.txt
# Only for real TikTok chat (or TikFinity):
pip install -r requirements-optional.txt
```

Set your TikTok handle under `bridge.tiktok_unique_id` in
`config/show.yaml`. `bridge.mode` can be `tiktok`, `tikfinity`, or `mock`.
`ZOMI_MOCK=1` (used by the mock run scripts) always forces mock chat.

## Spotify now playing (optional)

The stream overlay can show a phone-style **SPOTIFY · NOW PLAYING** notification
with the song you are playing in your own Spotify app or device. It shows the
cover, title, artist, and album, stays for 9 seconds, and drops in again when
the song changes. **Song requests are not included**; `!song` is ignored.

1. Open <https://developer.spotify.com/dashboard> and create a free app.
2. Add this redirect URI exactly: `http://127.0.0.1:8789/api/spotify/callback`.
3. Put the app's Client ID in `spotify.client_id` in `config/show.yaml` (or set
   `SPOTIFY_CLIENT_ID`). The included config already has a Client ID; add the
   new redirect URI to that app before you connect.
4. Start the quiz, open <http://127.0.0.1:8789/control>, and click
   **Connect Spotify**. Log in with your Spotify account.
5. Play music in your own Spotify app or device. The overlay shows the current
   song whenever it changes. Use **Disconnect** on `/control` to remove the
   saved login.

Spotify audio plays in your Spotify app/device, not in the browser. Capture that
audio in OBS with desktop audio. The connection is read-only: it asks only for
`user-read-currently-playing user-read-playback-state`, so it cannot start songs
or change volume. Login tokens are stored in `runs/spotify_token.json` and are
excluded by `.gitignore`.

## How a round works

1. A question appears with four options: `!1` `!2` `!3` `!4` (or `!a` `!b`
   `!c` `!d`). Categories: math, sequence, logic, odd one out, and spatial.
   Math and sequence questions come from templates, so the bank never runs
   out. Logic, odd-one-out, and spatial items are a curated set.
2. The first valid answer from each viewer counts. Later answers from the
   same viewer are ignored. Other comments are ignored.
3. When the timer ends (or the host presses **Reveal / Skip**), the correct
   option is shown with a short reason and the points for that round.
4. Points: +10 for a correct answer (double on a boss round), +5 while on a
   streak of 3 or more, and a small speed bonus of +3 / +2 / +1 for answering
   in the first 15% / 35% / 60% of the timer. A wrong answer scores 0 and
   resets the streak.
5. The leaderboard shows the top 10 for this stream with their score and a
   fictional IQ range (for example `110–119 · Pattern Hunter`). All-time top 3
   is saved in `runs/quiz_alltime.json`. **Reset session** clears session
   scores and keeps the all-time list.

## Controls

- Operator panel: **Start / Next**, **Pause**, **Resume**, **Reveal / Skip**,
  **Reset session**, **EMERGENCY STOP**, and **Connect / Disconnect Spotify**.
- Mock chat: type a comment or use the **Quick answer** buttons (`!1`–`!4`).
  Each quick answer counts as a new mock player.
- Hotkeys on `/control`: `1`–`4` quick answer, `Q` focus the answer box,
  `S` reveal / next, `K` emergency stop.

## Config (`config/show.yaml`)

| Key | Meaning |
| --- | --- |
| `bridge.mode` | `tiktok`, `tikfinity`, or `mock` |
| `bridge.tiktok_unique_id` | Your TikTok handle, e.g. `@zombimate` |
| `quiz.question_seconds` | Answer countdown per question (default 10 s) |
| `quiz.result_seconds` | Time the answer and points stay on screen (default 6 s) |
| `quiz.boss_every` | Every Nth question is a double-point boss round (default 10; `0` = off) |
| `quiz.boss_multiplier` | Boss-round points multiplier (default 2) |
| `quiz.base_points` | Points for a correct answer (default 10) |
| `quiz.streak_bonus` | Extra points on a streak (default 5) |
| `quiz.streak_threshold` | Streak length that earns the bonus (default 3) |
| `quiz.speed_bonus` | Speed bonus for the three time brackets (default `[3, 2, 1]`) |
| `quiz.speed_windows` | Time bracket limits as fractions of the timer (default `[0.15, 0.35, 0.60]`) |
| `quiz.leaderboard_size` | Rows on the session leaderboard (default 10) |
| `spotify.enabled` | Enable the Spotify now-playing mirror (default `true`) |
| `spotify.client_id` | Spotify app Client ID; empty shows setup help on `/control` |
| `spotify.redirect_uri` | Must match the redirect URI in your Spotify app (default `http://127.0.0.1:8789/api/spotify/callback`) |
| `spotify.poll_seconds` | How often to check the current Spotify track (default 4 s) |
| `spotify.scopes` | Read-only Spotify permissions (default `user-read-currently-playing user-read-playback-state`) |
| `server.port` | Server port (default 8789) |
| `server.control_token` | Empty = localhost-only control panel |
| `server.auto_start` | Start the first question automatically |

## TikTok Live notes

- TikTok has no official public chat API. The bridge uses the third-party
  `TikTokLive` library. It is unofficial and can break when TikTok changes.
  Test it before every stream.
- Signing uses a third-party provider (Euler Stream) with free community
  limits. An API key raises those limits.
- Stream delay means viewers see a question at slightly different times. The
  timer is 10 seconds by default; raise `quiz.question_seconds` if chat is
  slow.
- Keep the "fictional IQ" label on screen. Do not add prizes or betting.

## Project layout

```
IQ-MAxxing/
├── config/show.yaml       # bridge, quiz timings, server settings
├── server/
│   ├── app.py             # FastAPI + WebSocket + REST + static files
│   ├── quiz.py            # quiz rounds, scoring, leaderboard, fake IQ
│   ├── quiz_bank.py       # math/sequence generators + curated items
│   ├── spotify.py         # read-only Spotify login + now-playing poller
│   ├── events.py          # ChatEvent
│   ├── config.py          # YAML loading
│   └── bridge/            # mock, TikTok LIVE, and TikFinity adapters
├── web/
│   ├── quiz.html          # 1080x1920 stream view (OBS browser source)
│   ├── control.html       # operator panel
│   ├── css/quiz.css, css/control.css
│   └── js/quiz.js, js/control.js
├── tests/                 # pytest suite (mock flow)
├── runs/                  # logs + all-time leaderboard (gitignored)
├── run_quiz.cmd / .sh
├── run_quiz_mock.cmd / .sh
├── requirements.txt
└── requirements-optional.txt
```

## Tests

```bash
python -m pytest
```
