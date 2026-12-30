"""Builds watchtower-study-en.xml, a personal podcast feed for The Watchtower (Study Edition).

Unofficial. The feed only LINKS to the MP3 files on jw.org's own servers;
no audio is copied or stored here. Uses only Python's standard library.
"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

LANG = "E"            # jw.org language code (E = English)
MONTHS_BACK = 3       # how many past issues to include
MONTHS_AHEAD = 6      # study issues are posted months before their cover date
KEEP_ISSUES = 18      # older issues drop out of the feed

API = ("https://b.jw-cdn.org/apis/pub-media/GETPUBMEDIALINKS?output=json&pub=w"
       "&issue={issue}&fileformat=MP3&alllangs=0&langwritten={lang}&txtCMSLang={lang}")
STATE = Path("episodes.json")
FEED = Path("watchtower-study-en.xml")
LOGO = "https://personal-rss.github.io/feeds/watchtower-study-en.png"  # original design
ALLOWED_HOSTS = ("jw.org", "jw-cdn.org")  # jw.org's own servers


def fetch_issue(issue):
    """Return the MP3 list for an issue, or [] if it isn't posted yet."""
    req = urllib.request.Request(API.format(issue=issue, lang=LANG),
                                 headers={"User-Agent": "personal-podcast-feed/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["files"][LANG]["MP3"]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            if attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(5 * (attempt + 1))


def check_url(url):
    """Stop the run if a link is not on jw.org's own servers."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not any(
            host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
        sys.exit(f"Unexpected link, leaving the feed unchanged: {url}")


def issues_to_check(now):
    base = now.year * 12 + now.month - 1
    for n in range(base - MONTHS_BACK, base + MONTHS_AHEAD + 1):
        yield f"{n // 12}{n % 12 + 1:02d}"


def main():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    first_run = not STATE.exists()
    episodes = {} if first_run else json.loads(STATE.read_text(encoding="utf-8"))
    found = 0

    for issue in issues_to_check(now):
        tracks = [t for t in fetch_issue(issue)
                  if t.get("track") and t["file"]["url"].endswith(".mp3")]
        found += len(tracks)
        if not tracks:
            continue
        # New articles are dated when first seen, so the app treats them as new.
        # On the very first run, back issues use jw.org's file dates instead.
        base = now
        if first_run:
            newest = max(t["file"]["modifiedDatetime"] for t in tracks)
            base = datetime.fromisoformat(newest).replace(tzinfo=timezone.utc)
        count = max(t["track"] for t in tracks)
        for t in tracks:
            check_url(t["file"]["url"])
            key = f"w_{LANG}_{issue}_{t['track']:02d}"
            old = episodes.get(key, {})
            published = old.get("published") or (
                base - timedelta(minutes=count - t["track"])).isoformat()
            episodes[key] = {"issue": issue, "track": t["track"], "title": t["title"],
                             "url": t["file"]["url"], "size": t["filesize"],
                             "seconds": round(t["duration"]), "published": published}

    if not found:
        sys.exit("jw.org returned no articles at all; leaving the feed unchanged.")

    keep = set(sorted({e["issue"] for e in episodes.values()})[-KEEP_ISSUES:])
    episodes = {k: e for k, e in sorted(episodes.items()) if e["issue"] in keep}

    items = []
    for key, e in sorted(episodes.items(), key=lambda kv: kv[1]["published"], reverse=True):
        month = datetime.strptime(e["issue"], "%Y%m").strftime("%B %Y")
        items.append(f"""  <item>
    <title>{escape(e['title'])}</title>
    <description>{month} issue, article {e['track']}</description>
    <guid isPermaLink="false">{key}</guid>
    <pubDate>{format_datetime(datetime.fromisoformat(e['published']))}</pubDate>
    <enclosure url={quoteattr(e['url'])} length="{e['size']}" type="audio/mpeg"/>
    <itunes:duration>{e['seconds']}</itunes:duration>
  </item>""")

    STATE.write_text(json.dumps(episodes, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    FEED.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel>
  <title>JW: Watchtower (Study) English</title>
  <link>https://www.jw.org/en/library/magazines/</link>
  <description>Unofficial personal feed. Links to audio hosted on jw.org.</description>
  <language>en</language>
  <itunes:author>Unofficial; audio from jw.org</itunes:author>
  <itunes:image href="{LOGO}"/>
  <itunes:explicit>false</itunes:explicit>
  <itunes:block>Yes</itunes:block>
{chr(10).join(items)}
</channel>
</rss>
""", encoding="utf-8")
    print(f"{len(episodes)} articles in feed, {found} found on jw.org")


if __name__ == "__main__":
    main()
