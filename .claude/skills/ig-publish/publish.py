#!/usr/bin/env python3
"""
publish.py - post videos to Instagram as Reels through the official
Instagram Content Publishing API (Graph API). Standard library only.

    python3 publish.py check                         # token works? which account?
    python3 publish.py limit                         # posts used in the last 24h
    python3 publish.py refresh                       # renew the 60-day token
    python3 publish.py preflight video.mp4           # local checks, no network
    python3 publish.py reel video.mp4 --caption-file video.txt          # plan only
    python3 publish.py reel video.mp4 --caption-file video.txt --yes    # posts
    python3 publish.py reel --video-url https://... --caption "..." --yes
    python3 publish.py queue instagram/queue                            # plan only
    python3 publish.py queue instagram/queue --yes --limit 1            # posts

Nothing is posted without --yes. Without it every command prints what it would
do and stops.

Configuration, read from the environment or from instagram/.env (never commit
that file):

    IG_ACCESS_TOKEN   long-lived token for the Instagram professional account
    IG_USER_ID        optional; looked up from the token when missing
    IG_API_BASE       default https://graph.instagram.com  (Instagram Login)
                      use https://graph.facebook.com for Facebook Login tokens
    IG_API_VERSION    default v23.0

Queue layout: every video in the queue folder needs a caption file with the
same name, e.g. 2026-11-14-budget-tips.mp4 + 2026-11-14-budget-tips.txt.
An optional .json with the same name sets per-video options:
    {"share_to_feed": true, "thumb_offset_ms": 1500, "cover_url": "https://..."}
Videos are posted in filename order. After a successful post the video and its
sidecar files move to the posted folder and a line is appended to
posted.jsonl.
"""

import argparse
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAPTION_LINTER = HERE.parent / "ig-caption" / "caption.py"
VIDEO_EXT = {".mp4", ".mov"}
MAX_CAPTION = 2200
MAX_HASHTAGS = 5
MAX_BYTES = 300 * 1024 * 1024        # Reels upload limit in the API docs
MIN_SEC, MAX_SEC = 3, 15 * 60
POLL_EVERY = float(os.environ.get("IG_POLL_SECONDS", 10))
POLL_TIMEOUT = 15 * 60


# ---------------------------------------------------------------- config

def find_env_file():
    for base in [Path.cwd(), *Path.cwd().parents, HERE]:
        p = base / "instagram" / ".env"
        if p.is_file():
            return p
    return None


def load_config():
    env_file = find_env_file()
    file_vals = {}
    if env_file:
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            file_vals[k.strip()] = v.strip().strip('"').strip("'")
    get = lambda k, d=None: os.environ.get(k) or file_vals.get(k) or d
    return {
        "token": get("IG_ACCESS_TOKEN"),
        "user_id": get("IG_USER_ID"),
        "base": get("IG_API_BASE", "https://graph.instagram.com").rstrip("/"),
        "version": get("IG_API_VERSION", "v23.0"),
    }


class ApiError(Exception):
    pass


class Api:
    def __init__(self, cfg):
        if not cfg["token"]:
            raise ApiError("IG_ACCESS_TOKEN is not set. See .claude/skills/ig-publish/SETUP.md.")
        self.cfg = cfg
        self.token = cfg["token"]

    def url(self, path):
        return f'{self.cfg["base"]}/{self.cfg["version"]}/{path.lstrip("/")}'

    def _send(self, req):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read().decode() or "{}"
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            try:
                err = json.loads(body).get("error", {})
                msg = err.get("error_user_msg") or err.get("message") or body
            except ValueError:
                msg = body
            raise ApiError(f"HTTP {e.code}: {msg}") from None
        except urllib.error.URLError as e:
            raise ApiError(f"network error: {e.reason}") from None
        data = json.loads(body)
        if isinstance(data, dict) and "error" in data:
            raise ApiError(data["error"].get("message", body))
        return data

    def get(self, path, **params):
        q = urllib.parse.urlencode(params)
        req = urllib.request.Request(self.url(path) + (f"?{q}" if q else ""))
        req.add_header("Authorization", f"Bearer {self.token}")
        return self._send(req)

    def post(self, path, **params):
        data = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
        req = urllib.request.Request(self.url(path), data=data, method="POST")
        req.add_header("Authorization", f"Bearer {self.token}")
        return self._send(req)

    def upload(self, uri, video):
        size = video.stat().st_size
        req = urllib.request.Request(uri, data=video.read_bytes(), method="POST")
        req.add_header("Authorization", f"OAuth {self.token}")
        req.add_header("offset", "0")
        req.add_header("file_size", str(size))
        req.add_header("Content-Type", mimetypes.guess_type(video.name)[0] or "video/mp4")
        return self._send(req)

    def user_id(self):
        if not self.cfg["user_id"]:
            me = self.get("me", fields="user_id,username")
            self.cfg["user_id"] = str(me.get("user_id") or me.get("id"))
        return self.cfg["user_id"]


# ---------------------------------------------------------------- checks

def ffprobe(video):
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(video)],
            capture_output=True, text=True, timeout=60)
        return json.loads(out.stdout or "{}")
    except (subprocess.SubprocessError, ValueError):
        return None


def preflight_video(video):
    """Return (problems, warnings, facts) for a local video file."""
    problems, warnings, facts = [], [], {}
    if not video.is_file():
        return [f"{video}: file not found"], warnings, facts
    if video.suffix.lower() not in VIDEO_EXT:
        problems.append(f"{video.name}: Reels must be .mp4 or .mov")
    size = video.stat().st_size
    facts["size_mb"] = round(size / 1048576, 1)
    if size > MAX_BYTES:
        problems.append(f"{video.name}: {facts['size_mb']} MB, over the 300 MB upload limit")
    info = ffprobe(video)
    if info is None:
        warnings.append("ffprobe not available, skipped codec/duration/aspect checks")
        return problems, warnings, facts
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float(info.get("format", {}).get("duration") or 0)
    facts["seconds"] = round(dur, 1)
    if not v:
        problems.append("no video stream")
    else:
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        facts["resolution"] = f"{w}x{h}"
        facts["video_codec"] = v.get("codec_name")
        if v.get("codec_name") not in ("h264", "hevc"):
            problems.append(f"video codec {v.get('codec_name')}: Instagram needs H.264 or HEVC")
        if w and h:
            ratio = w / h
            if abs(ratio - 9 / 16) > 0.02:
                warnings.append(f"aspect {w}x{h} is not 9:16; it will be cropped or letterboxed")
            if w < 540:
                warnings.append(f"width {w}px is low; 1080x1920 is recommended")
    if a and a.get("codec_name") != "aac":
        problems.append(f"audio codec {a.get('codec_name')}: Instagram needs AAC")
    if dur and dur < MIN_SEC:
        problems.append(f"{dur:.1f}s long; Reels must be at least {MIN_SEC}s")
    if dur > MAX_SEC:
        problems.append(f"{dur:.0f}s long; Reels can be at most 15 minutes")
    return problems, warnings, facts


def check_caption(text, lint=True):
    """Return (problems, warnings). Runs ig-caption's linter when available."""
    problems, warnings = [], []
    if len(text) > MAX_CAPTION:
        problems.append(f"caption is {len(text)} characters, limit {MAX_CAPTION}")
    tags = [w for w in text.split() if w.startswith("#") and len(w) > 1]
    if len(tags) > MAX_HASHTAGS:
        problems.append(f"{len(tags)} hashtags, Instagram allows {MAX_HASHTAGS}")
    if lint and CAPTION_LINTER.is_file():
        r = subprocess.run([sys.executable, str(CAPTION_LINTER), "-", "--json"],
                           input=text, capture_output=True, text=True)
        try:
            res = json.loads(r.stdout)
            for c in res.get("checks", []):
                status = c.get("status")
                line = f'{c.get("check", "")}: {c.get("detail", "")}'
                if status == "FAIL":
                    problems.append("caption lint " + line)
                elif status == "WARN":
                    warnings.append("caption lint " + line)
        except ValueError:
            pass
    return problems, warnings


# ---------------------------------------------------------------- posting

def wait_for_container(api, cid, quiet=False):
    start = time.time()
    while True:
        st = api.get(cid, fields="status_code,status")
        code = st.get("status_code")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise ApiError(f"container {cid} {code}: {st.get('status', '')}")
        if time.time() - start > POLL_TIMEOUT:
            raise ApiError(f"container {cid} still {code} after {POLL_TIMEOUT}s")
        if not quiet:
            print(f"    processing ({code})...", flush=True)
        time.sleep(POLL_EVERY)


def post_reel(api, caption, video=None, video_url=None, opts=None):
    opts = opts or {}
    uid = api.user_id()
    params = {
        "media_type": "REELS",
        "caption": caption,
        "share_to_feed": "true" if opts.get("share_to_feed", True) else "false",
        "thumb_offset": opts.get("thumb_offset_ms"),
        "cover_url": opts.get("cover_url"),
    }
    if video_url:
        params["video_url"] = video_url
    else:
        params["upload_type"] = "resumable"
    print("  1/4 creating media container", flush=True)
    c = api.post(f"{uid}/media", **params)
    cid = c["id"]
    if video is not None:
        print(f"  2/4 uploading {video.name}", flush=True)
        uri = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{api.cfg['version']}/{cid}"
        api.upload(uri, video)
    else:
        print("  2/4 Instagram is fetching the video URL", flush=True)
    print("  3/4 waiting for Instagram to process it", flush=True)
    wait_for_container(api, cid)
    print("  4/4 publishing", flush=True)
    media_id = api.post(f"{uid}/media_publish", creation_id=cid)["id"]
    permalink = None
    try:
        permalink = api.get(media_id, fields="permalink").get("permalink")
    except ApiError:
        pass
    return {"media_id": media_id, "container_id": cid, "permalink": permalink}


# ---------------------------------------------------------------- commands

def report(problems, warnings, facts=None):
    if facts:
        print("  " + "  ".join(f"{k}={v}" for k, v in facts.items()))
    for w in warnings:
        print(f"  WARN  {w}")
    for p in problems:
        print(f"  FAIL  {p}")


def cmd_check(cfg, args):
    api = Api(cfg)
    me = api.get("me", fields="user_id,username,account_type,media_count")
    print(f"OK  @{me.get('username')}  id={me.get('user_id') or me.get('id')}  "
          f"type={me.get('account_type', '?')}  posts={me.get('media_count', '?')}")
    return 0


def cmd_refresh(cfg, args):
    """Long-lived Instagram Login tokens last 60 days; refreshing resets the clock."""
    api = Api(cfg)
    q = urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": api.token})
    r = api._send(urllib.request.Request(f'{cfg["base"]}/refresh_access_token?{q}'))
    new, days = r.get("access_token"), int(r.get("expires_in", 0)) // 86400
    env_file = find_env_file()
    if new and env_file and not os.environ.get("IG_ACCESS_TOKEN"):
        lines = [f"IG_ACCESS_TOKEN={new}" if l.strip().startswith("IG_ACCESS_TOKEN=") else l
                 for l in env_file.read_text().splitlines()]
        env_file.write_text("\n".join(lines) + "\n")
        print(f"token refreshed, valid ~{days} days, saved to {env_file}")
    else:
        print(f"token refreshed, valid ~{days} days. Store the new token where you keep it:")
        print(new)
    return 0


def cmd_limit(cfg, args):
    api = Api(cfg)
    r = api.get(f"{api.user_id()}/content_publishing_limit", fields="quota_usage,config")
    d = (r.get("data") or [{}])[0]
    total = d.get("config", {}).get("quota_total", "?")
    print(f"published in the last 24h: {d.get('quota_usage', '?')} of {total}")
    return 0


def cmd_preflight(cfg, args):
    bad = 0
    for v in args.videos:
        p, w, f = preflight_video(Path(v))
        print(f"{'FAIL' if p else 'OK  '}  {v}")
        report(p, w, f)
        bad += bool(p)
    return 1 if bad else 0


def read_caption(args):
    if args.caption_file:
        return Path(args.caption_file).read_text().strip()
    return (args.caption or "").strip()


def cmd_reel(cfg, args):
    if not args.video and not args.video_url:
        print("give a video file or --video-url", file=sys.stderr)
        return 2
    caption = read_caption(args)
    video = Path(args.video) if args.video else None
    problems, warnings, facts = [], [], {}
    if video:
        problems, warnings, facts = preflight_video(video)
    cp, cw = check_caption(caption, lint=not args.no_lint)
    problems += cp if not args.force_caption else []
    warnings += cw + (cp if args.force_caption else [])
    opts = {"share_to_feed": not args.no_feed, "thumb_offset_ms": args.thumb_offset_ms,
            "cover_url": args.cover_url}
    print(f"REEL  {video or args.video_url}")
    report(problems, warnings, facts)
    print("  caption, first 125 characters:  " + caption[:125].replace("\n", " / "))
    if problems:
        print("NOT POSTED: fix the FAIL lines first.")
        return 1
    if not args.yes:
        print("PLAN ONLY. Re-run with --yes to post.")
        return 0
    res = post_reel(Api(cfg), caption, video=video, video_url=args.video_url, opts=opts)
    print(f"POSTED  media_id={res['media_id']}  {res['permalink'] or ''}")
    return 0


def queue_items(qdir):
    for v in sorted(p for p in qdir.iterdir() if p.suffix.lower() in VIDEO_EXT):
        yield v, v.with_suffix(".txt"), v.with_suffix(".json")


def cmd_queue(cfg, args):
    qdir = Path(args.dir)
    posted_dir = Path(args.posted) if args.posted else qdir.parent / "posted"
    log = Path(args.log) if args.log else qdir.parent / "posted.jsonl"
    items = list(queue_items(qdir))
    if not items:
        print(f"queue {qdir} is empty")
        return 0
    api = Api(cfg) if args.yes else None
    done = failed = 0
    for video, cap_file, opt_file in items:
        if args.limit and done >= args.limit:
            break
        print(f"\nREEL  {video.name}")
        if not cap_file.is_file():
            print(f"  SKIP  no caption file {cap_file.name}")
            continue
        caption = cap_file.read_text().strip()
        opts = json.loads(opt_file.read_text()) if opt_file.is_file() else {}
        p, w, f = preflight_video(video)
        cp, cw = check_caption(caption, lint=not args.no_lint)
        p, w = p + (cp if not args.force_caption else []), w + cw + (cp if args.force_caption else [])
        report(p, w, f)
        print("  caption, first 125 characters:  " + caption[:125].replace("\n", " / "))
        if p:
            print("  SKIP  fix the FAIL lines first")
            failed += 1
            continue
        if not args.yes:
            print("  PLAN ONLY")
            done += 1
            continue
        try:
            res = post_reel(api, caption, video=video, opts=opts)
        except ApiError as e:
            print(f"  ERROR {e}")
            failed += 1
            continue
        posted_dir.mkdir(parents=True, exist_ok=True)
        for src in (video, cap_file, opt_file):
            if src.is_file():
                shutil.move(str(src), str(posted_dir / src.name))
        entry = {"posted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "file": video.name, **res, "caption_start": caption[:125]}
        with log.open("a") as fh:
            fh.write(json.dumps(entry) + "\n")
        print(f"  POSTED  {res['permalink'] or res['media_id']}")
        done += 1
    verb = "posted" if args.yes else "ready to post"
    print(f"\n{done} {verb}, {failed} blocked." + ("" if args.yes else " Re-run with --yes to post."))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description="Post Reels through the Instagram Content Publishing API.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="verify the token and show the account")
    sub.add_parser("limit", help="show the 24h publishing quota")
    sub.add_parser("refresh", help="refresh the 60-day access token")
    pf = sub.add_parser("preflight", help="check video files locally")
    pf.add_argument("videos", nargs="+")

    def common(p):
        p.add_argument("--yes", action="store_true", help="actually post")
        p.add_argument("--no-lint", action="store_true", help="skip the ig-caption linter")
        p.add_argument("--force-caption", action="store_true",
                       help="post even if the caption checks fail")

    r = sub.add_parser("reel", help="post one Reel")
    r.add_argument("video", nargs="?")
    r.add_argument("--video-url", help="public URL Instagram can fetch, instead of a local file")
    r.add_argument("--caption")
    r.add_argument("--caption-file")
    r.add_argument("--thumb-offset-ms", type=int)
    r.add_argument("--cover-url")
    r.add_argument("--no-feed", action="store_true", help="Reels tab only, not the main feed")
    common(r)
    q = sub.add_parser("queue", help="post every captioned video in a folder")
    q.add_argument("dir")
    q.add_argument("--limit", type=int, default=0, help="post at most N")
    q.add_argument("--posted", help="where posted files go (default: ../posted)")
    q.add_argument("--log", help="posted log (default: ../posted.jsonl)")
    common(q)
    args = ap.parse_args()
    cfg = load_config()
    try:
        return {"check": cmd_check, "limit": cmd_limit, "refresh": cmd_refresh,
                "preflight": cmd_preflight,
                "reel": cmd_reel, "queue": cmd_queue}[args.cmd](cfg, args)
    except ApiError as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
