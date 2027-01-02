"""Supplement YouTube discovery with bounded reads of public organizer listing pages.

No accounts, API keys, browser impersonation, or retries. Only advertised cash
events with clear PUBG Mobile identity and an upcoming start are added; existing
hand-checked entries, organizer information and all other data are preserved.
"""
import datetime as dt
import html
import re
import urllib.request
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
MSK = ZoneInfo("Europe/Moscow")
VIOHY = "https://viohy.com/pubg-mobile-turnuva.php"
BIGPLAY = "https://bigplay.gg/en/esports-mobile-tournaments/pubg-mobile"
HEADERS = {"User-Agent": "PUBG-Finder/1.0 (public community tournament listings)"}
KEEP = ["name","org","orgName","regions","start","end","regEnd","ongoing","days",
        "prize","prizeText","fee","feeText","register","page","about","results",
        "logo","stages","sched","at"]


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=15) as r:
        if urlsplit(r.geturl()).hostname != urlsplit(url).hostname:
            raise ValueError("Unexpected source redirect")
        return r.read(2_000_000).decode("utf-8", "replace")


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", s)).split())


def group(pattern, s):
    m = re.search(pattern, s, flags=re.I | re.S)
    return clean(m.group(1)) if m else ""


def cards(page, prefix):
    return re.finditer(r'<a\b([^>]*?href="' + re.escape(prefix) + r'([^"?#]+)"[^>]*)>(.*?)</a>',
                       page, re.I | re.S)


def event(id, name, org, regions, start, end, deadline, prize, page, extra):
    day = start.astimezone(IST).date().isoformat()
    return dict(id=id, name=name, org=org, orgName="VioHY" if org=="viohy" else "BIGPLAY",
                regions=regions, start=day, end=end, regEnd=deadline,
                ongoing=False, days=1 if end else 0, prize=prize,
                prizeText="Advertised prize; payout not independently confirmed.",
                fee=None, feeText="Not stated on public listing; check before entering.",
                register=page, page=page, about=extra,
                results=[], logo="", stages=[], sched=None, at=int(start.timestamp()*1000),
                keep=KEEP)


def viohy(page, now, rates):
    if "PUBG Mobile" not in page and "PUBG MOBILE" not in page and "PUBGMOBILE" not in page:
        return []
    found = []
    for m in cards(page, "/tournament.php?id="):
        attrs, num, body = m.groups()
        if not num.isdigit() or "data-tournament-card-id" not in attrs or "KAYITLAR AÇIK" not in body:
            continue
        if not re.search(r'\bvc-cover\s+pubg\b', body, re.I):
            continue
        name = group(r'class="[^"]*vc-meta-title"[^>]*title="([^"]+)"', body)
        start = group(r'data-countdown-target="([^"]+)"', body)
        deadline = group(r'data-card-registration-end="([^"]+)"', body)
        price = group(r'class="vc-finance-prize"[^>]*>.*?<strong>(.*?)</strong>', body)
        if not (name and start and deadline and re.fullmatch(r"[\d.]+\s*₺", price)) or not rates.get("TRY"):
            continue
        try:
            amount = int(price.replace("₺","").replace(".","").strip())
            begins, closes = dt.datetime.fromisoformat(start), dt.datetime.fromisoformat(deadline)
            if not begins.tzinfo or not closes.tzinfo or not now < closes <= begins:
                continue
            if not 10 <= amount/float(rates["TRY"]) <= 50000 or begins > now+dt.timedelta(days=90):
                continue
        except (ValueError, TypeError, ZeroDivisionError):
            continue
        url = "https://viohy.com/tournament.php?id="+num
        about=("Public PUBG Mobile event card shows registration open. Starts "
               + begins.astimezone(IST).strftime("%d %b, %I:%M %p IST")
               + "; entry closes "+closes.astimezone(IST).strftime("%d %b, %I:%M %p IST")
               + ". Check current slot availability, format and region eligibility on the organizer site.")
        found.append(event("viohy-"+num, "VioHY "+name, "viohy", ["Türkiye"], begins,
                           begins.astimezone(IST).date().isoformat(),
                           closes.astimezone(IST).date().isoformat(),
                           dict(a=amount,c="TRY",k="total"),url,about))
    return found


def bigplay(page, now, rates):
    found=[]
    for m in cards(page, "/en/esports-mobile-tournaments/"):
        _, slug, body=m.groups()
        if not re.fullmatch(r"[a-z0-9-]+pubg-mobile", slug) or "is-active" not in body:
            continue
        name=group(r'class="tc-mobile__title"[^>]*>(.*?)</p>',body)
        date=group(r'class="tc-mobile__meta"[^>]*>(.*?)</p>',body)
        price=group(r'class="tc-mobile__prize"[^>]*>(.*?)</p>',body)
        if not re.search(r'\bPUBG Mobile\b',name,re.I) or not re.fullmatch(r"[\d,]+\s*\$",price):
            continue
        match=re.fullmatch(r"(\d{1,2}) ([A-Za-z]+), (\d{2}:\d{2}) МСК",date)
        if not match: continue
        try:
            amount=int(price.replace("$","").replace(",","").strip())
            if not 10<=amount<=50000: continue
            # Calendar labels omit a year; accept only the unique next date within 90 days.
            possible=[]
            for y in (now.astimezone(MSK).year,now.astimezone(MSK).year+1):
                start=dt.datetime.strptime(f"{y} {match[1]} {match[2]} {match[3]}","%Y %d %B %H:%M").replace(tzinfo=MSK)
                if now<start<=now+dt.timedelta(days=90): possible.append(start)
            if len(possible)!=1: continue
            begins=possible[0]
        except (ValueError, TypeError): continue
        url="https://bigplay.gg/en/esports-mobile-tournaments/"+slug
        about=("Organizer lists registration as active. Starts "
               + begins.astimezone(IST).strftime("%d %b, %I:%M %p IST")
               + ". Closing date, end date, entry requirements and available slots are not stated on the listing; check the event details.")
        found.append(event("bigplay-"+slug,name,"bigplay",["Worldwide","Russia"],begins,"","",dict(a=amount,c="USD",k="total"),url,about))
    return found


def refresh(data, now, fetcher=fetch):
    orgs={o["id"] for o in data["orgs"]}
    existing={e["id"] for e in data["events"]}
    urls={e.get(k,"").rstrip("/") for e in data["events"] for k in ("page","register")}
    count=0
    for org,url,parse in (("viohy",VIOHY,viohy),("bigplay",BIGPLAY,bigplay)):
        if org not in orgs: continue
        try:
            rows=parse(fetcher(url),now,data.get("rates",{}))
        except (OSError,ValueError,KeyError,TypeError) as error:
            print("Public source unavailable:",org,type(error).__name__,flush=True)
            continue
        for row in rows:
            if row["id"] in existing or row["page"].rstrip("/") in urls: continue
            data["events"].append(row)
            existing.add(row["id"]); urls.add(row["page"].rstrip("/")); count+=1
        print("Public source:",org,len(rows),"upcoming advertised cash listings",flush=True)
    return count
