---
name: ig-publish
description: >-
  Post videos to the user's Instagram account as Reels through Instagram's
  official Content Publishing API - one video, or every captioned video waiting
  in instagram/queue. Checks the video file and the caption before anything goes
  out, posts only with an explicit yes, and logs what was posted. Use when the
  user says "post this", "upload these videos", "publish the queue", "put this on
  Instagram", or a Reel and its caption are ready.
---

# ig-publish

The one skill in the pack that posts. Everything else writes; this sends.

It uses the official Instagram Content Publishing API only: no browser
automation, no password, no third-party poster. Those break Instagram's Terms
and get accounts blocked. The tradeoff is a one-time setup in Meta's developer
dashboard, described in [SETUP.md](SETUP.md). If `publish.py check` fails,
walk the user through that file instead of trying anything else.

```bash
python3 publish.py check                               # token works? which account?
python3 publish.py limit                               # 24h quota used
python3 publish.py preflight video.mp4                 # local file checks only
python3 publish.py reel video.mp4 --caption-file video.txt         # plan only
python3 publish.py reel video.mp4 --caption-file video.txt --yes   # posts
python3 publish.py queue instagram/queue                           # plan only
python3 publish.py queue instagram/queue --yes --limit 1           # posts one
python3 publish.py refresh                             # renew the 60-day token
```

Paths are relative to the repo root. The script is in this skill's folder.

## The queue

```
instagram/queue/2026-11-14-index-funds.mp4    the video
instagram/queue/2026-11-14-index-funds.txt    its caption (required)
instagram/queue/2026-11-14-index-funds.json   options (optional)
```

Options: `{"share_to_feed": true, "thumb_offset_ms": 1500, "cover_url": "https://..."}`.
Videos go out in filename order, so a date prefix sets the order. A video
with no caption file is skipped, never posted bare. After a post, the video
and its sidecars move to `instagram/posted/` and a line goes into
`instagram/posted.jsonl` with the permalink.

If the user's videos are somewhere else (Google Drive, an upload in this
chat), copy them into the queue first with a dated name.

## The loop

1. `publish.py check`. If it fails, stop and go to SETUP.md.
2. For each video without a caption, write one with `/ig-caption` (it already
   runs `/ig-human`). Read `instagram/voice.md` first. Save it next to the
   video as `.txt`.
3. Run the command **without** `--yes`. It runs the file checks (MP4/MOV,
   H.264/HEVC + AAC, 3s to 15min, under 300 MB, 9:16 warning) and the caption
   checks (2,200 characters, five hashtags, the `ig-caption` linter). Fix every
   FAIL. Re-encode a failing video with ffmpeg if the user agrees:
   `ffmpeg -i in.mov -c:v libx264 -pix_fmt yuv420p -c:a aac -movflags +faststart out.mp4`
4. Show the user the plan: each file, the first 125 characters of its caption,
   and any WARN lines. **Ask for a yes.**
5. On yes, re-run with `--yes`. Report each permalink.
6. Append to `instagram/log.md`: date, file, format, hook, permalink. `/ig-audit`
   and `/ig-plan` read it.
7. Commit the queue changes, `posted.jsonl` and `log.md` if working in git.

## When posting can run without asking each time

Only when the user has said so for a specific batch or schedule, in their own
words, for example "post one video from the queue every weekday at 6pm".
Then run `queue instagram/queue --yes --limit 1` on that schedule. Any FAIL
still blocks the post; a blocked video is reported, never forced. Never pass
`--force-caption` on an unattended run.

## Rules

- Never post without `--yes`, and never add `--yes` without the user's yes.
- Never print, log or commit the access token. It lives in `instagram/.env`
  (gitignored) or the `IG_ACCESS_TOKEN` environment variable.
- Respect the quota. Check `limit` before a large batch; the API caps posts per
  24 hours.
- No fabricated numbers in captions. If the caption has a `{{placeholder}}`
  left in it, it is not ready.
- If Instagram returns an error, report it as returned. Do not retry the same
  post in a loop: a container that errored can leave a half-made post.
