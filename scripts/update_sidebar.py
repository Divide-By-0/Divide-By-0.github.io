#!/usr/bin/env python3
"""Bake the homepage sidebar (Thoughts headings + tweets) into index.html.

REASON: the sidebar used to be filled entirely in the visitor's browser:
  - Thoughts fetched blog.aayushg.com/thoughts, which sends no CORS headers, so
    it always fell back to the r.jina.ai proxy. Ad blockers, privacy browsers,
    corporate networks and jina rate limits made it show "Couldn't fetch
    headings" for some visitors (reported via screenshot, 2026-12-16).
  - The X timeline widget (widgets.js) renders nothing for logged-out viewers
    and is blocked by most tracking protection, so the Twitter box was empty.
    Tweets now come from data/tweet_ids.txt via fxtwitter, newest first, with
    replies and zk/crypto tweets excluded (see CRYPTO_RE).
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
HANDLE = "yush_g"
# REASON: X offers no anonymous "latest tweets" feed any more. The old embed feed
# (syndication.twitter.com timeline-profile) is frozen around March 2025, and
# most of it is zk/crypto, which the user does not want shown (2026-12-16).
# So tweets come from an ID list (data/tweet_ids.txt), and each ID is resolved
# through the public fxtwitter API, which works without login. New IDs are
# appended by `--discover`, run on the Mac: it mines the user's own
# yush_g/status/<id> URLs from Chrome history and the coast screen-history
# index. CI cannot discover IDs; it only refreshes text and likes for known ones.
TWEET_IDS = ROOT / "data" / "tweet_ids.txt"
FX_URL = "https://api.fxtwitter.com/" + HANDLE + "/status/{}"
MAX_TWEETS = 10
# User rule (2026-12-16): never show zk or crypto tweets on the homepage.
# Matched case-insensitively on whole words in the tweet text. Err toward excluding.
CRYPTO_RE = re.compile(
    r"\b(zk\w*|zero[- ]knowledge|snarks?|starks?|circom|noir|plonk|halo2|crypto\w*|blockchains?|"
    r"on[- ]?chain|off[- ]?chain|mainnet|testnet|ethereum|eth|ethbogota|ethglobal|devcon|bitcoin|btc|"
    r"solana|defi|nfts?|web3|tokens?|wallets?|airdrops?|daos?|evm|l2s?|rollups?|stablecoins?|"
    r"coinbase|vitalik|polygon|zkemail|zkp2p|sxg|merkle|nullifiers?|smart contracts?|"
    r"witness encryption|bls|kzg|fhe|psi|mpc|tee|attest\w*|provably secure|buidl\w*|"
    r"public goods|polymarket|kalshi|prediction markets?|obfuscation|"
    r"proofs? of|proving|provers?|verifiers? contract|auction on-?chain|second price auction|0x\w+)\b",
    re.I,
)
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


def is_crypto(text):
    # "iO" (indistinguishability obfuscation) is checked case-sensitively so plain "io"/"IO" don't match.
    return bool(CRYPTO_RE.search(text) or re.search(r"\biO\b", text))


def tweets_html():
    ids = [l.split("#")[0].strip() for l in TWEET_IDS.read_text().splitlines()]
    tweets = []
    for tid in filter(None, ids):
        try:
            t = json.loads(fetch(FX_URL.format(tid))).get("tweet")
        except Exception as e:  # NOTE: one deleted/unreachable tweet must not drop the rest
            print(f"tweet {tid}: {e}", file=sys.stderr)
            continue
        if not t or t["author"]["screen_name"].lower() != HANDLE:
            continue
        text = t.get("text") or ""
        # Skip replies/retweets: they read as fragments out of context.
        if t.get("replying_to") or text.startswith("@") or text.startswith("RT "):
            continue
        if is_crypto(text):
            continue
        text = re.sub(r"\s*https://t\.co/\S+\s*$", "", text).strip()
        if not text:
            continue
        tweets.append({
            "id": t["id"],
            "date": datetime.strptime(t["created_at"], "%a %b %d %H:%M:%S %z %Y"),
            "text": text,
        })
    # Newest first: the box should read as "what I'm posting lately".
    tweets.sort(key=lambda t: t["date"], reverse=True)
    tweets = tweets[:MAX_TWEETS]
    if len(tweets) < 3:  # REASON: fxtwitter outage shouldn't wipe a good snapshot
        raise RuntimeError(f"only {len(tweets)} usable tweets")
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


def discover_ids():
    """Mac-only: add the user's own tweet IDs seen in Chrome history or coast OCR."""
    import glob, shutil, sqlite3, subprocess
    found = set()
    pat = re.compile(rf"(?:x|twitter)\.com/{HANDLE}/status/(\d{{15,20}})", re.I)
    for hist in glob.glob(str(Path.home() / "Library/Application Support/Google/Chrome/*/History")):
        try:
            con = sqlite3.connect(f"file:{hist}?immutable=1", uri=True)  # immutable: Chrome holds a lock
            for (u,) in con.execute("select url from urls where url like ?", (f"%{HANDLE}/status/%",)):
                found.update(pat.findall(u))
        except sqlite3.Error:
            pass
    if shutil.which("coast"):
        r = subprocess.run(["coast", "query", "fts", f'"{HANDLE}"', "--limit", "5000", "--json"],
                           capture_output=True, text=True)
        try:
            for f in json.loads(r.stdout or "[]"):
                found.update(pat.findall((f.get("url") or "") + " " + (f.get("ocr_text") or "")))
        except ValueError:
            pass
    known = {l.split("#")[0].strip() for l in TWEET_IDS.read_text().splitlines()}
    new = sorted(found - known, key=int)
    if new:
        with TWEET_IDS.open("a") as fh:
            fh.write("".join(i + "\n" for i in new))
    print(f"discover: {len(new)} new tweet IDs")


def splice(doc, name, body):
    pat = re.compile(rf"(<!-- {name}:start -->)(.*?)(\n[ \t]*<!-- {name}:end -->)", re.S)
    if not pat.search(doc):
        raise RuntimeError(f"markers for {name} not found in index.html")
    return pat.sub(lambda m: m.group(1) + "\n" + body + m.group(3), doc, count=1)


def main():
    if "--discover" in sys.argv:
        discover_ids()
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
