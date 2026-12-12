"""Respect Da Game podcast: his own feed + the /podcast/ page.

Merges two sources into one list:
  - the episodes he hosts himself (uploaded in iRun's Podcast Studio, released one a week), read from the
    rdg-studio function's public list, and
  - the back catalog still on Spotify for Creators (its RSS),
then writes podcast/episodes.json, his own podcast feed podcast/feed.xml (Apple/Spotify tags, old episodes keep
their original guids so apps don't duplicate them after a feed move), the cover art, and the episode list +
schema.org JSON-LD in podcast/index.html between the EPISODES markers.

    python scripts/podcast_feed.py            # fetch RSS, then render
    python scripts/podcast_feed.py --offline  # render from podcast/episodes.json only
"""
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DIR = os.path.join(ROOT, "podcast")
DATA = os.path.join(DIR, "episodes.json")
PAGE = os.path.join(DIR, "index.html")
RSS = "https://anchor.fm/s/de0b624/podcast/rss"
APPLE = "https://podcasts.apple.com/us/podcast/respect-da-game-podcast-hosted-by-ali-hoodstar365/id1480161956"
SPOTIFY = "https://open.spotify.com/show/3ACx1fa4Feutj1tWFZc06h"
PAGE_URL = "https://hsw365.github.io/links/podcast/"
FEED_URL = PAGE_URL + "feed.xml"
FEED = os.path.join(DIR, "feed.xml")
SELF = "https://lsxdlmrjrcivxwgfkpop.supabase.co/functions/v1/rdg-studio?a=public"
OWNER_EMAIL = "hsw365media@gmail.com"
AUTHOR = "Hoodstar365 (Elvin Torres Sr.)"
SHOW_TITLE = "Respect Da Game Podcast"
SHOW_DESC = ("Respect Da Game is the real-talk podcast hosted by Hoodstar365 (Elvin Torres Sr.): U.S. Army veteran, "
             "author of Hoodlum Soldier, recording artist and founder of HSW365 Media. Urban America's view on hustle, "
             "faith, money, culture and the obstacles between people and their dreams.\n\n"
             "Guests, sponsors and booking: hsw365media@gmail.com\nInstagram: @hoodstar365 and @hsw365media\n"
             "Shop: hsw365.net\nAll links: hsw365.github.io/links")
SHOW_LIST = 12
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "HSW365-podcast-page/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def clean_text(s, n=220):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    return (s[: n - 1].rsplit(" ", 1)[0] + "…") if len(s) > n else s


def fetch(old):
    root = ET.fromstring(get(RSS))
    ch = root.find("channel")
    keep = {e.get("audio"): e for e in old.get("episodes", [])}
    eps = []
    for it in ch.findall("item"):
        enc = it.find("enclosure")
        audio = enc.get("url") if enc is not None else ""
        try:
            date = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            date = ""
        ep = {"title": (it.findtext("title") or "").strip(), "date": date,
              "duration": (it.findtext(IT + "duration") or "").strip(), "audio": audio,
              "link": (it.findtext("link") or "").strip(), "desc": clean_text(it.findtext("description"), 170),
              "notes": clean_text(it.findtext("description"), 1500), "guid": (it.findtext("guid") or audio).strip(),
              "bytes": int((enc.get("length") if enc is not None else 0) or 0),
              "mime": (enc.get("type") if enc is not None else "") or "audio/mpeg"}
        if keep.get(audio, {}).get("spotify"):
            ep["spotify"] = keep[audio]["spotify"]
        eps.append(ep)
    eps.sort(key=lambda e: e["date"], reverse=True)
    cats = []
    for c in ch.findall(IT + "category"):
        sub = c.find(IT + "category")
        cats.append([c.get("text", ""), sub.get("text", "") if sub is not None else ""])
    img = ch.find(IT + "image")
    cover = img.get("href") if img is not None else ""
    if cover:
        try:
            raw = get(cover)
            try:  # keep the hero image light: 860px JPEG
                import io
                from PIL import Image
                im = Image.open(io.BytesIO(raw)).convert("RGB")
                art = im.copy(); art.thumbnail((3000, 3000))
                if min(art.size) >= 1400:  # podcast apps want 1400-3000 px square artwork on his own host
                    art.save(os.path.join(DIR, "artwork.jpg"), "JPEG", quality=88, optimize=True)
                im.thumbnail((860, 860))
                im.save(os.path.join(DIR, "cover.jpg"), "JPEG", quality=84, optimize=True, progressive=True)
            except Exception:
                open(os.path.join(DIR, "cover.jpg"), "wb").write(raw)
        except Exception as e:
            print("cover skipped:", e)
    return {"show": (ch.findtext("title") or "").strip(), "cover": cover, "categories": cats or [["Society & Culture", ""]],
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "total": len(eps), "episodes": eps}


def fetch_self():
    """Episodes he hosts himself that are already released (the function only returns those)."""
    out = []
    for r in json.loads(get(SELF)).get("episodes", []):
        t = int(r.get("duration_sec") or 0)
        out.append({"title": r["title"], "date": r["pub_at"][:19] + "Z", "duration": f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}" if t else "",
                    "audio": r["audio_url"], "link": PAGE_URL, "desc": clean_text(r.get("notes"), 170),
                    "notes": clean_text(r.get("notes"), 1500), "guid": r["guid"], "bytes": int(r.get("bytes") or 0),
                    "mime": r.get("mime") or "audio/mpeg", "explicit": bool(r.get("explicit", True)), "self": True})
    return out


def write_feed(data):
    from xml.sax.saxutils import escape as x
    from email.utils import format_datetime
    art = PAGE_URL + ("artwork.jpg" if os.path.exists(os.path.join(DIR, "artwork.jpg")) else "cover.jpg")
    cats = "".join(
        f'<itunes:category text="{x(a)}">' + (f'<itunes:category text="{x(b)}"/>' if b else "") + "</itunes:category>"
        for a, b in data.get("categories") or [["Society & Culture", ""]] if a)
    items = []
    for ep in data["episodes"]:
        try:
            pub = format_datetime(datetime.strptime(ep["date"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc))
        except Exception:
            continue
        desc = (ep.get("notes") or ep["title"]) + "\n\nHosted by Hoodstar365. Guests, sponsors and booking: " + OWNER_EMAIL
        items.append(
            "<item>"
            f"<title>{x(ep['title'])}</title>"
            f"<description><![CDATA[{desc.replace(']]>', ']] >')}]]></description>"
            f"<link>{x(ep.get('link') or PAGE_URL)}</link>"
            f'<guid isPermaLink="false">{x(ep.get("guid") or ep["audio"])}</guid>'
            f"<pubDate>{pub}</pubDate>"
            f'<enclosure url="{x(ep["audio"])}" length="{int(ep.get("bytes") or 0)}" type="{x(ep.get("mime") or "audio/mpeg")}"/>'
            + (f"<itunes:duration>{secs(ep['duration'])}</itunes:duration>" if ep.get("duration") else "")
            + f"<itunes:explicit>{'true' if ep.get('explicit', True) else 'false'}</itunes:explicit>"
            f"<itunes:episodeType>full</itunes:episodeType><itunes:image href=\"{x(art)}\"/>"
            "</item>")
    now = format_datetime(datetime.now(timezone.utc))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" '
           'xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/" '
           'xmlns:podcast="https://podcastindex.org/namespace/1.0">\n<channel>'
           f"<title>{x(SHOW_TITLE)}</title><link>{PAGE_URL}</link><language>en-us</language>"
           f'<atom:link href="{FEED_URL}" rel="self" type="application/rss+xml"/>'
           f"<description><![CDATA[{SHOW_DESC}]]></description>"
           f"<itunes:summary><![CDATA[{SHOW_DESC}]]></itunes:summary>"
           f"<itunes:author>{x(AUTHOR)}</itunes:author>"
           f"<itunes:owner><itunes:name>{x(AUTHOR)}</itunes:name><itunes:email>{OWNER_EMAIL}</itunes:email></itunes:owner>"
           f"<managingEditor>{OWNER_EMAIL} ({x(AUTHOR)})</managingEditor>"
           f'<itunes:image href="{x(art)}"/><image><url>{x(art)}</url><title>{x(SHOW_TITLE)}</title><link>{PAGE_URL}</link></image>'
           f"{cats}<itunes:explicit>true</itunes:explicit><itunes:type>episodic</itunes:type>"
           f"<copyright>&#169; {datetime.now().year} HSW365 Media LLC</copyright><lastBuildDate>{now}</lastBuildDate>"
           "<podcast:locked>no</podcast:locked>"
           + "".join(items) + "</channel></rss>\n")
    open(FEED, "w", encoding="utf-8").write(xml)


def secs(d):
    p = [int(x) for x in re.findall(r"\d+", d or "")]
    t = 0
    for x in p[-3:]:
        t = t * 60 + x
    return t


def dur_iso(d):
    t = secs(d)
    return f"PT{t // 3600}H{t % 3600 // 60}M{t % 60}S" if t else ""


def dur_label(d):
    t = secs(d)
    if not t:
        return ""
    h, m = t // 3600, t % 3600 // 60
    return f"{h} hr {m} min" if h else f"{max(m, 1)} min"


def day(d):
    try:
        return datetime.strptime(d[:10], "%Y-%m-%d").strftime("%b %-d, %Y")
    except Exception:
        return ""


def render(data):
    eps = data["episodes"][:SHOW_LIST]
    e = html.escape
    rows = []
    for i, ep in enumerate(eps):
        listen = ep.get("spotify") or (ep.get("link") if not ep.get("self") else None) or SPOTIFY
        num = len(data["episodes"]) - i if data.get("total") else ""
        rows.append(
            f'<li class="ep" data-audio="{e(ep["audio"])}" data-title="{e(ep["title"])}">'
            f'<button class="play" type="button" aria-label="Play {e(ep["title"])}"><span class="ico"></span></button>'
            f'<div class="meta"><h3>{e(ep["title"])}</h3>'
            f'<p><time datetime="{e(ep["date"])}">{day(ep["date"])}</time>'
            + (f' &middot; {dur_label(ep["duration"])}' if ep.get("duration") else "")
            + (f' &middot; Ep. {num}' if num else "")
            + "</p>"
            + (f'<p class="desc">{e(ep["desc"])}</p>' if ep.get("desc") else "")
            + f'</div><a class="out" href="{e(listen)}" target="_blank" rel="noopener" aria-label="Open {e(ep["title"])} on Spotify">&#8599;</a></li>')
    latest = eps[0] if eps else None
    ld = {"@context": "https://schema.org", "@type": "PodcastSeries", "name": "Respect Da Game Podcast",
          "alternateName": data.get("show"), "url": PAGE_URL, "webFeed": FEED_URL,
          "image": data.get("cover") or "https://d3t3ozftmdmh3i.cloudfront.net/production/podcast_uploaded/2228305/2228305-1672670878341-0ee8b5faf01b4.jpg",
          "description": "Respect Da Game is the podcast hosted by Hoodstar365: real talk on urban life, hustle, faith and the obstacles between people and their dreams.",
          "author": {"@type": "Person", "name": "Elvin Torres Sr.", "alternateName": "Hoodstar365", "url": "https://hsw365.net/"},
          "publisher": {"@type": "Organization", "name": "HSW365 Media LLC", "url": "https://hsw365media.com/"},
          "sameAs": [APPLE, SPOTIFY],
          "episode": [{"@type": "PodcastEpisode", "name": ep["title"], "datePublished": ep["date"][:10],
                       "timeRequired": dur_iso(ep.get("duration")), "url": ep.get("link") or PAGE_URL,
                       "associatedMedia": {"@type": "MediaObject", "contentUrl": ep["audio"]}} for ep in eps[:10]]}
    block = ("<!--EPISODES:START-->\n"
             f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>\n'
             + (f'<script>window.RDG_LATEST={json.dumps({"title": latest["title"], "date": latest["date"], "audio": latest["audio"], "dur": dur_label(latest.get("duration")), "link": latest.get("spotify") or latest.get("link")}, ensure_ascii=False)};'
                f'window.RDG_TOTAL={json.dumps(data.get("total"))};</script>\n' if latest else "")
             + '<ol class="eps">' + "".join(rows) + "</ol>\n<!--EPISODES:END-->")
    page = open(PAGE, encoding="utf-8").read()
    page = re.sub(r"<!--EPISODES:START-->.*?<!--EPISODES:END-->", lambda m: block, page, flags=re.S)
    open(PAGE, "w", encoding="utf-8").write(page)


def main():
    old = json.load(open(DATA)) if os.path.exists(DATA) else {"episodes": []}
    data = old
    if "--offline" not in sys.argv:
        back = [e for e in old.get("episodes", []) if not e.get("self")]
        mine = [e for e in old.get("episodes", []) if e.get("self")]
        try:
            fresh = fetch(old)
            back = fresh["episodes"]
            data = fresh
        except Exception as e:
            print("Spotify for Creators RSS fetch failed, keeping last back catalog:", e)
            data = dict(old)
        try:
            mine = fetch_self()
        except Exception as e:
            print("Self-hosted list fetch failed, keeping last list:", e)
        # an old episode he now hosts himself keeps its Spotify link for the page's "listen on Spotify" arrow
        by_guid = {e.get("guid"): e for e in back}
        for e in mine:
            o = by_guid.get(e.get("guid"))
            if o:
                for k in ("spotify", "link"):
                    if o.get(k):
                        e[k] = o[k]
        seen = {e["guid"] for e in mine if e.get("guid")}
        eps = mine + [e for e in back if e.get("guid") not in seen]
        eps.sort(key=lambda e: e["date"], reverse=True)
        data["episodes"] = eps
        data["total"] = len(eps)
        data["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        json.dump(data, open(DATA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    render(data)
    write_feed(data)
    print(f"{len(data['episodes'])} episodes, newest: {data['episodes'][0]['title'] if data['episodes'] else '-'}")


if __name__ == "__main__":
    main()
