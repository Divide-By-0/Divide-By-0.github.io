#!/usr/bin/env python3
"""Bake the homepage sidebar (Thoughts headings + tweets) into index.html.

REASON: the sidebar used to be filled entirely in the visitor's browser:
  - Thoughts fetched blog.aayushg.com/thoughts, which sends no CORS headers, so
    it always fell back to the r.jina.ai proxy. Ad blockers, privacy browsers,
    corporate networks and jina rate limits made it show "Couldn't fetch
    headings" for some visitors (reported via screenshot, 2026-12-16).
  - The X timeline widget (widgets.js) renders nothing for logged-out viewers
    and is blocked by most tracking protection, so the Twitter box was empty.
Now this script (run daily by .github/workflows/sidebar-snapshot.yml) writes
static HTML between the <!-- thoughts:start/end --> and <!-- tweets:start/end -->
markers. The page shows real content with zero third-party requests; the inline
JS only *upgrades* the Thoughts list if a live fetch succeeds.

If a source fails or returns suspiciously little, the existing snapshot is kept
(never replaced with an empty list). Stdlib only, so CI needs no installs.
"""
import html
import json
import re
import sys
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
THOUGHTS_URL = "https://blog.aayushg.com/thoughts"
# NOTE: public, unauthenticated endpoint that backs X's embed widget. It returns a
# ranked (not chronological) set of ~100 of the account's tweets and has not
# shown tweets newer than ~2025 since X restricted embeds. Good enough for a
# "highlights" box; the box links to the live profile for recent posts.
TWEETS_URL = "https://syndication.twitter.com/srv/timeline-profile/screen-name/yush_g"
HANDLE = "yush_g"
MAX_TWEETS = 6
MIN_THOUGHTS = 5  # below this, assume the blog page changed shape and keep the old snapshot


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sidebar-snapshot)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


class H3Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items, self._cur = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "h3":
            self._cur = {"id": dict(attrs).get("id"), "text": ""}

    def handle_data(self, data):
        if self._cur is not None:
            self._cur["text"] += data

    def handle_endtag(self, tag):
        if tag == "h3" and self._cur is not None:
            self._cur["text"] = " ".join(self._cur["text"].split())
            if self._cur["text"] and self._cur["id"]:
                self.items.append(self._cur)
            self._cur = None


def thoughts_html():
    p = H3Parser()
    p.feed(fetch(THOUGHTS_URL))
    if len(p.items) < MIN_THOUGHTS:
        raise RuntimeError(f"only {len(p.items)} h3 headings found")
    lis = "\n".join(
        f'              <li><a href="{THOUGHTS_URL}#{html.escape(i["id"])}" target="_blank">{html.escape(i["text"])}</a></li>'
        for i in p.items
    )
    return len(p.items), lis


def tweets_html():
    page = fetch(TWEETS_URL)
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    entries = json.loads(m.group(1))["props"]["pageProps"]["timeline"]["entries"]
    tweets = []
    for e in entries:
        t = e.get("content", {}).get("tweet")
        if not t or t["user"]["screen_name"].lower() != HANDLE:
            continue
        text = t.get("full_text", "")
        # Skip replies/retweets: they read as fragments out of context.
        if text.startswith("@") or text.startswith("RT ") or t.get("in_reply_to_status_id_str"):
            continue
        # Drop trailing t.co media/quote links; keep the prose.
        text = re.sub(r"\s*https://t\.co/\S+\s*$", "", text).strip()
        if not text:
            continue
        tweets.append({
            "id": t["id_str"],
            "date": datetime.strptime(t["created_at"], "%a %b %d %H:%M:%S %z %Y"),
            "text": text,
            "likes": t.get("favorite_count", 0),
        })
    # Most-liked first: this is a highlights box, and the feed isn't chronological anyway.
    tweets.sort(key=lambda t: t["likes"], reverse=True)
    tweets = tweets[:MAX_TWEETS]
    if not tweets:
        raise RuntimeError("no tweets parsed")
    out = []
    for t in tweets:
        text = " ".join(t["text"].split())  # tweets use blank lines; collapse for a one-paragraph snippet
        snippet = text if len(text) <= 120 else text[:117].rstrip() + "…"
        snippet = html.escape(snippet)
        out.append(
            f'              <li><a href="https://x.com/{HANDLE}/status/{t["id"]}" target="_blank">{snippet}</a>'
            f' <span class="muted tweet-date">{t["date"].strftime("%b %Y")}</span></li>'
        )
    return len(tweets), "\n".join(out)


def splice(doc, name, body):
    pat = re.compile(rf"(<!-- {name}:start -->)(.*?)(\n[ \t]*<!-- {name}:end -->)", re.S)
    if not pat.search(doc):
        raise RuntimeError(f"markers for {name} not found in index.html")
    return pat.sub(lambda m: m.group(1) + "\n" + body + m.group(3), doc, count=1)


def main():
    doc = INDEX.read_text()
    new, ok = doc, True
    for name, fn in (("thoughts", thoughts_html), ("tweets", tweets_html)):
        try:
            n, body = fn()
            new = splice(new, name, body)
            print(f"{name}: {n} items")
        except Exception as e:  # REASON: one broken source must not blank the other or the old snapshot
            ok = False
            print(f"{name}: kept existing snapshot ({e})", file=sys.stderr)
    if new != doc:
        INDEX.write_text(new)
        print("index.html updated")
    else:
        print("no changes")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
