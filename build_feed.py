"""Builds personal podcast feeds for The Watchtower (study and public) and Awake!

Unofficial. The feeds only LINK to the MP3 files on jw.org's own servers;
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

MONTHS_BACK = 3       # how far back to look for issues not seen before
MONTHS_AHEAD = 9      # issues are posted months before their cover date

# pub, lang: jw.org's codes (E = English, F = French). since: oldest issue to include when a feed is first built.
# keep: how many issues stay in the feed; older ones drop out.
FEEDS = [
    {"pub": "w", "lang": "E", "name": "watchtower-study-en", "since": "202609", "keep": 18,
     "title": "JW: Watchtower (Study) English"},
    {"pub": "w", "lang": "F", "name": "watchtower-study-fr", "since": "202609", "keep": 18,
     "title": "JW: Tour de Garde (Étude) Français"},
    {"pub": "wp", "lang": "E", "name": "watchtower-public-en", "since": "202201", "keep": 18,
     "title": "JW: Watchtower (Public) English"},
    {"pub": "g", "lang": "E", "name": "awake-en", "since": "202201", "keep": 18,
     "title": "JW: Awake! English"},
]

# Wording for each language. months: names for the article descriptions.
TEXT = {
    "E": {"code": "en", "item": "{month} {year} issue, article {track}",
          "about": "Unofficial personal feed. Links to audio hosted on jw.org.",
          "author": "Unofficial; audio from jw.org",
          "months": "January February March April May June July August September "
                    "October November December".split()},
    "F": {"code": "fr", "item": "Numéro {month} {year}, article {track}",
          "about": "Flux personnel non officiel. Liens vers les fichiers audio de jw.org.",
          "author": "Non officiel ; audio de jw.org",
          "months": ["de janvier", "de février", "de mars", "d'avril", "de mai", "de juin",
                     "de juillet", "d'août", "de septembre", "d'octobre", "de novembre",
                     "de décembre"]},
}

API = ("https://b.jw-cdn.org/apis/pub-media/GETPUBMEDIALINKS?output=json&pub={pub}"
       "&issue={issue}&fileformat=MP3&alllangs=0&langwritten={lang}&txtCMSLang={lang}")
STATE = Path("episodes.json")
SITE = "https://personal-rss.github.io/feeds/"
ALLOWED_HOSTS = ("jw.org", "jw-cdn.org")  # jw.org's own servers


def fetch_issue(pub, lang, issue):
    """Return the MP3 list for an issue, or [] if it isn't posted yet."""
    req = urllib.request.Request(API.format(pub=pub, issue=issue, lang=lang),
                                 headers={"User-Agent": "personal-podcast-feed/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["files"][lang]["MP3"]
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


def issues_to_check(now, since, known):
    """Recent and upcoming months, plus known issues in case jw.org moves a file."""
    base = now.year * 12 + now.month - 1
    first = base - MONTHS_BACK
    if not known:
        first = min(first, int(since[:4]) * 12 + int(since[4:]) - 1)
    months = {f"{n // 12}{n % 12 + 1:02d}" for n in range(first, base + MONTHS_AHEAD + 1)}
    return sorted(months | known)


def update_episodes(feed, episodes, now):
    """Return this feed's episodes, refreshed from jw.org."""
    pub, lang = feed["pub"], feed["lang"]
    first_run = not episodes
    known = {e["issue"] for e in episodes.values()}
    found = 0
    for issue in issues_to_check(now, feed["since"], known):
        tracks = [t for t in fetch_issue(pub, lang, issue)
                  if t.get("track") and t["file"]["url"].endswith(".mp3")]
        found += len(tracks)
        if not tracks:
            continue
        # New articles are dated when first seen, so the app treats them as new.
        # When a feed is first built, back issues use jw.org's file date or the
        # cover month, whichever is earlier (old files were re-uploaded later).
        base = now
        if first_run:
            newest = max(t["file"]["modifiedDatetime"] for t in tracks)
            base = min(datetime.fromisoformat(newest).replace(tzinfo=timezone.utc),
                       datetime.strptime(issue, "%Y%m").replace(tzinfo=timezone.utc))
        count = max(t["track"] for t in tracks)
        for t in tracks:
            check_url(t["file"]["url"])
            key = f"{pub}_{lang}_{issue}_{t['track']:02d}"
            old = episodes.get(key, {})
            published = old.get("published") or (
                base - timedelta(minutes=count - t["track"])).isoformat()
            episodes[key] = {"issue": issue, "track": t["track"], "title": t["title"],
                             "url": t["file"]["url"], "size": t["filesize"],
                             "seconds": round(t["duration"]), "published": published}
    if not found:
        sys.exit(f"jw.org returned nothing for {feed['title']}; leaving all feeds unchanged.")
    print(f"{feed['title']}: {found} found on jw.org")
    keep = set(sorted({e["issue"] for e in episodes.values()})[-feed["keep"]:])
    return {k: e for k, e in sorted(episodes.items()) if e["issue"] in keep}


def feed_xml(feed, episodes):
    text = TEXT[feed["lang"]]
    items = []
    for key, e in sorted(episodes.items(), key=lambda kv: kv[1]["published"], reverse=True):
        about = text["item"].format(month=text["months"][int(e["issue"][4:]) - 1],
                                    year=e["issue"][:4], track=e["track"])
        items.append(f"""  <item>
    <title>{escape(e['title'])}</title>
    <description>{escape(about)}</description>
    <guid isPermaLink="false">{key}</guid>
    <pubDate>{format_datetime(datetime.fromisoformat(e['published']))}</pubDate>
    <enclosure url={quoteattr(e['url'])} length="{e['size']}" type="audio/mpeg"/>
    <itunes:duration>{e['seconds']}</itunes:duration>
  </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel>
  <title>{escape(feed['title'])}</title>
  <link>https://www.jw.org/en/library/magazines/</link>
  <description>{escape(text['about'])}</description>
  <language>{text['code']}</language>
  <itunes:author>{escape(text['author'])}</itunes:author>
  <itunes:image href="{SITE}{feed['name']}.png"/>
  <itunes:explicit>false</itunes:explicit>
  <itunes:block>Yes</itunes:block>
{chr(10).join(items)}
</channel>
</rss>
"""


def main():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    updated = {}
    for feed in FEEDS:
        prefix = f"{feed['pub']}_{feed['lang']}_"
        mine = {k: e for k, e in state.items() if k.startswith(prefix)}
        updated[feed["name"]] = update_episodes(feed, mine, now)

    # Write only after every feed was read successfully.
    merged = {k: e for eps in updated.values() for k, e in eps.items()}
    STATE.write_text(json.dumps(merged, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for feed in FEEDS:
        Path(f"{feed['name']}.xml").write_text(feed_xml(feed, updated[feed["name"]]), encoding="utf-8")


if __name__ == "__main__":
    main()
