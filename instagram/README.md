# Instagram workspace

The Instagram skills in `.claude/skills/` read and write their state here, so
it travels with the repo instead of living on one machine.

| path | what it is | written by |
| --- | --- | --- |
| `voice.md` | how you sound on camera. **Fill this in first.** | you, or `/ig-reel` from three of your reels |
| `queue/` | videos waiting to post, each with a same-name `.txt` caption | you, `/ig-caption` |
| `posted/` | videos that went out | `/ig-publish` |
| `posted.jsonl` | one line per post: time, file, media id, permalink | `/ig-publish` |
| `log.md` | what was posted and with which hook | `/ig-reel`, `/ig-publish` |
| `swipe.md` | what's working in your niche | `/ig-viral` |
| `plan.md` | this week's plan | `/ig-plan` |
| `.env` | your access token. **Gitignored, never commit it.** | you, see `.claude/skills/ig-publish/SETUP.md` |

## Posting videos

1. One-time setup: `.claude/skills/ig-publish/SETUP.md`.
2. Drop videos in `queue/`, named with a date so they post in order:
   `2026-11-14-index-funds.mp4`.
3. Ask Claude: "caption the videos in the queue, then show me the plan".
4. Say yes. Claude runs `/ig-publish` and reports each permalink.

For a schedule ("one video every weekday at 6pm"), say so once and Claude can
set up a scheduled task that posts the next captioned video in the queue.

Large videos: GitHub rejects files over 100 MB. Keep big ones outside git (for
example in Google Drive) and have Claude copy them into `queue/` when it's time
to post.

## The skills

`/ig-reel` `/ig-viral` `/ig-caption` `/ig-carousel` `/ig-story` `/ig-profile`
`/ig-plan` `/ig-human` `/ig-comment` `/ig-reply` `/ig-dm` `/ig-repurpose`
`/ig-audit` are from Jake Schincariol's MIT-licensed
[instagram-agent-skill](https://github.com/Jakeschincariol/instagram-agent-skill)
(license in `.claude/skills/LICENSE-instagram-agent-skill`). They write; they
don't post. `/ig-publish` was added here and is the only one that posts, using
Instagram's official Content Publishing API.
