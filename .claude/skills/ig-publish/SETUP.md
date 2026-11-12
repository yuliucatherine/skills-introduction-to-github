# Setting up Instagram posting (one time, about 20 minutes)

`publish.py` posts through Instagram's official API. Instagram only lets an
app post to an account that has granted it permission, so you create a small
private app in Meta's developer dashboard and give it a token for your own
account. You do this once. Meta changes its dashboard labels often, so if a
menu name below doesn't match, look for the closest one.

## 1. Make the Instagram account a professional account

In the Instagram app: Settings → Account type and tools → Switch to
professional account. Creator or Business both work. It's free, and you can
switch back.

## 2. Create a Meta developer app

1. Go to developers.facebook.com and log in. Register as a developer if asked.
2. My Apps → Create app.
3. Use case: **"Manage messaging & content on Instagram"** (the Instagram
   API). App type Business if it asks.
4. Name it something private, like "my reels poster".

## 3. Connect your Instagram account and get a token

1. In the app, open **Instagram → API setup with Instagram login**.
2. Under "Generate access tokens", click **Add account** and log in to the
   Instagram account you want to post to. If it asks you to add it as an
   Instagram tester first, do that under App roles → Roles, then accept the
   invite in Instagram (Settings → Apps and websites → Tester invites).
3. Make sure the permissions include `instagram_business_basic` and
   `instagram_business_content_publish`.
4. Click **Generate token** and copy it. It's a long-lived token, valid for
   60 days. `publish.py refresh` renews it before it expires.

If you're only posting to your own account, you usually don't need Meta's app
review. That's only for apps that other people's accounts log in to.

## 4. Give the token to publish.py

**On your own computer:** create `instagram/.env` in this repo (it's
gitignored, so it never gets committed):

```
IG_ACCESS_TOKEN=paste-the-token-here
```

Then run `python3 .claude/skills/ig-publish/publish.py check`. You should see
`OK @yourhandle`.

**In a Claude Code cloud session:** don't paste the token into the chat. The
cloud environment also has to be allowed to reach `graph.instagram.com` and
`rupload.facebook.com`. Ask Claude to set that up; it shows you an approval
prompt for the network change and a secure form for the token.

If you made the app with Facebook Login instead (Instagram account linked to
a Facebook Page), also set `IG_API_BASE=https://graph.facebook.com` and
`IG_USER_ID=<your Instagram business account id>`.

## Limits worth knowing

- Reels only from this tool: MP4 or MOV, H.264/HEVC video, AAC audio, 3
  seconds to 15 minutes, up to 300 MB, 9:16 (1080x1920) recommended.
- There's a cap on API posts per 24 hours. `publish.py limit` shows it.
- Posts made through the API look the same as posts from the app.
