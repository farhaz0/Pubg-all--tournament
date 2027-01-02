"""Looks for PUBG Mobile scrims and tournaments streamed on YouTube this week that name a money prize, and adds
them to data.json, and BGMI events that colleges post on Unstop to bgmi.json. GitHub runs it every hour, with a few searches each time. Stops at once when YouTube says no."""
import datetime as dt, html, json, re, sys, time, urllib.parse, urllib.request

PER_RUN = 10
NAMES_PER_RUN = 6  # General words mostly find noise. The exact name of an organiser finds its next season.
KEEP_EVENT, KEEP_ORG = 5, 14  # Days since the channel was last seen.
SMALLEST = 10  # US dollars.
AUTO = 'auto-'

QUERIES = open('searches.txt', encoding='utf-8').read().split('\n')
HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x64) pubg-finder', 'Accept-Language': 'en'}

GAME = re.compile(r'pubg ?m|pubgm|pubg|пубг|пабг|ببجي|پابجی|パブジー|배그|배틀그라운드', re.I)
MATCH = re.compile(r'scrim|tourn|prize ?pool|league|\bcup\b|championship|invitational|qualif|semi ?-?final|grand ?-?final|paid|series|clash|showdown|'
                   r'turnamen|berhadiah|turnuva|ödül|torneo|campeonato|turnier|turniej|тэмцээн|турнир|праки|приз|'
                   r'بطول|سكر[يم]|مسابق|اسکریم|แข่ง|giải|大会|대회|스크림', re.I)
OTHER = re.compile(r'bgm[il1]|bgis|free ?fire|\bff\b|cheat|hack|metro|roblox|fortnite|valorant|delta ?force|blood ?strike|call of duty|codm|honor of kings|'
                   r'scarfall|pubg ?:? ?pc|\bemulator hack|battlegrounds mobile india|efootball|clash of clans|чит|метро|how to|reaction|highlights?|montage|'
                   r'giveaway|\bapps?\b|فري فاير|هكر|ميترو|₹', re.I)
OFFICIAL = re.compile(r'\b(PMGC|PMWC|PMSL|PMGO|PMNC|PMCL|PMCC|PMCI|PMWR|PMRC|PEL|WEC ?26|IESF|EWC)\b|global championship|world cup', re.I)
INDIA = re.compile(r'\bupi\b|₹|\binr\b|paytm|phonepe', re.I)

# region, currency, words that give the country away
PLACES = [('Pakistan', 'PKR', 'ur', r'🇵🇰|\bPKT\b|\bPKR\b|pakistan|jazzcash|easypaisa'),
          ('Nepal', 'NPR', 'ne', r'🇳🇵|\bNPT\b|\bNPR\b|\bNRs\b|nepal|esewa|khalti'),
          ('Bangladesh', 'BDT', 'bn', r'🇧🇩|\bBDT\b|\[BD\]|bangladesh|bkash|৳|taka'),
          ('Asia', 'LKR', 'en', r'🇱🇰|\bLKR\b|sri ?lanka'),
          ('Asia', 'MNT', 'mn', r'🇲🇳|₮|төгрөг|тэмцээн|mongolia'),
          ('Asia', 'IDR', 'id', r'🇮🇩|\bWIB\b|berhadiah|indonesia'),
          ('Asia', 'MYR', 'ms', r'🇲🇾|\bMYR\b|malaysia'),
          ('Asia', 'PHP', 'en', r'🇵🇭|\bPHP\b|philippines'),
          ('Middle East', 'SAR', 'ar', r'🇸🇦|\bSAR\b|\bKSA\b|saudi|السعودي'),
          ('Middle East', 'AED', 'ar', r'🇦🇪|\bAED\b|\bUAE\b|dubai|الامارات|الإمارات'),
          ('Middle East', 'KWD', 'ar', r'🇰🇼|\bKWD\b|kuwait|الكويت'),
          ('Middle East', 'QAR', 'ar', r'🇶🇦|\bQAR\b|qatar|قطر'),
          ('Middle East', 'IQD', 'ar', r'🇮🇶|\bIQD\b|iraq|العراق'),
          ('Middle East', 'EGP', 'ar', r'🇪🇬|\bEGP\b|egypt|جنيه|مصر'),
          ('Türkiye', 'TRY', 'tr', r'🇹🇷|₺|türkiye|ödül|turnuva'),
          ('Central Asia', 'KZT', 'ru', r'🇰🇿|₸|тенге|казахстан'),
          ('Central Asia', 'UZS', 'uz', r"🇺🇿|so['ʻ‘’`]?m\b|uzbekistan|o['ʻ‘’`]zbek"),
          ('Central Asia', 'KGS', 'ru', r'🇰🇬|кыргызстан'),
          ('Russia', 'RUB', 'ru', r'🇷🇺|₽|\bруб|праки|\bМСК\b'),
          ('Africa', 'ETB', 'en', r'🇪🇹|\bETB\b|birr|ethiopia'),
          ('Africa', 'NGN', 'en', r'🇳🇬|₦|naira|nigeria'),
          ('Americas', 'BRL', 'pt', r'🇧🇷|R\$|brasil'),
          ('Europe', 'EUR', 'en', r'€|\bEUR\b')]
PLACES = [(r, c, l, re.compile(p, re.I)) for r, c, l, p in PLACES]

UNIT = (r'PKR|NPR|NRs?\.?|BDT|TK|taka|LKR|IDR|Rp|USDT?|dollars?|EUR|euros?|SAR|AED|KWD|QAR|IQD|EGP|KZT|UZS|TL|MNT|MYR|RM|PHP|ETB|birr|NGN|naira|'
        r"Rs\.?|rupees|руб\w*|тенге|сом|so['ʻ‘’`]?m|төгрөг|ريال|درهم|دينار|جنيه|دولار|[$€₺₽৳₮₸₦]")
CODES = {'$': 'USD', 'USDT': 'USD', 'DOLLAR': 'USD', 'DOLLARS': 'USD', 'دولار': 'USD', '€': 'EUR', 'EURO': 'EUR', 'EUROS': 'EUR', '₺': 'TRY', 'TL': 'TRY',
         '৳': 'BDT', 'TK': 'BDT', 'TAKA': 'BDT', 'NRS': 'NPR', 'NR': 'NPR', '₮': 'MNT', 'ТӨГРӨГ': 'MNT', '₸': 'KZT', 'ТЕНГЕ': 'KZT', '₦': 'NGN', 'NAIRA': 'NGN',
         'BIRR': 'ETB', 'RP': 'IDR', 'RM': 'MYR', '₽': 'RUB'}
LOCAL = {'RS', 'RUPEES', 'ريال', 'درهم', 'دينار', 'جنيه', 'СОМ'}  # Other money in other countries, so the country decides.
NUMBER = r'(\d{1,3}(?: \d{3})+(?!\d)|\d[\d.,]*)\s?(k\b|lakhs?\b|lac\b|juta|сая|million|mln|[أا]لف)?\s?\+?'
AFTER = re.compile(rf'(?<![\w.,])({UNIT})?\s?{NUMBER}[ ]?({UNIT})?(?!\w)[^\n\d|]{{0,14}}?(?:prize|winning|cash|призов|جوائز)', re.I)
BEFORE = re.compile(rf'(?:prize\s?-?pool|prize|призов\w+(?: фонд)?|ödül(?: havuzu)?|hadiah|berhadiah|total|جوائز|الجائزة|جائزة)[^\n\d|]{{0,24}}?({UNIT})?\s?{NUMBER}[ ]?({UNIT})?(?!\w)', re.I)
TIMES = {'k': 1e3, 'lakh': 1e5, 'lakhs': 1e5, 'lac': 1e5, 'juta': 1e6, 'сая': 1e6, 'million': 1e6, 'mln': 1e6, 'الف': 1e3, 'ألف': 1e3}


def place(text):
    return next((p for p in PLACES if p[3].search(text)), None)


def prize(text, currency):
    """The prize as {'a': 50000, 'c': 'PKR'}, or None when no currency can be told."""
    for pattern in (AFTER, BEFORE):
        for before, digits, many, after in pattern.findall(text):
            digits = re.sub(r'[.,](?=\d{3}(?!\d))', '', digits.rstrip('.,').replace(' ', '')).replace(',', '.')
            try: amount = float(digits) * TIMES.get(many.lower(), 1)
            except ValueError: continue
            unit = (after or before).upper().rstrip('.')
            if unit.startswith('РУБ'): unit = 'RUB'
            if re.fullmatch(r"SO['ʻ‘’`]?M", unit): unit = 'UZS'
            if not unit or unit in LOCAL: unit = currency if unit or many or amount >= 1000 else None
            if not unit or not amount or (not many and not (after or before) and 2020 <= amount <= 2035): continue
            return {'a': amount, 'c': CODES.get(unit, unit), 'k': 'total'}
    return None


LINK = re.compile(r'https?://(?:chat\.whatsapp\.com|wa\.me|(?:www\.)?whatsapp\.com/channel|discord\.gg|discord\.com/invite|t\.me|forms\.gle|docs\.google\.com/forms|(?:www\.)?instagram\.com|(?:www\.)?facebook\.com)/[\w@+/=.-]+')
PHONE = re.compile(r'(?<!\d)(?:\+?92|0)[ -]?(3\d{2})[ -]?(\d{7})(?!\d)')
NAMES = [('chat.whatsapp', 'WhatsApp group'), ('whatsapp.com/channel', 'WhatsApp channel'), ('wa.me', 'WhatsApp'), ('discord', 'Discord'), ('t.me', 'Telegram'),
         ('forms', 'Sign-up form'), ('instagram', 'Instagram'), ('facebook', 'Facebook')]


def contacts(text, links):
    """Real ways to reach them, chat groups first."""
    found = [l.rstrip('.-') for l in links if LINK.match(l)] + [m[0].rstrip('.-') for m in LINK.finditer(text) if not text[m.end():m.end() + 1] == '…']
    # Only numbers given for signing up. Streamers also post numbers for gifts, and those are nobody's business.
    lines = [l for l in text.split('\n') if re.search(r'whats ?app|\bw/?a\b|contact|regist|slot|booking', l, re.I) and not re.search(r'easy ?pais|jazz ?cash|donat', l, re.I)]
    found = [l for l in found if '...' not in l] + [f'https://wa.me/92{a}{b}' for a, b in PHONE.findall('\n'.join(lines))]
    out = {}
    for link in found:
        name = next(n for k, n in NAMES if k in link)
        out.setdefault(name, {'label': name, 'url': link})
    order = [n for _, n in NAMES]
    return sorted(out.values(), key=lambda c: order.index(c['label']))[:4]


class Refused(Exception): pass


def get(url, site='youtube.com'):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=25) as r:
        if site not in r.geturl(): raise Refused(r.geturl()[:60])
        return r.read().decode('utf-8', 'replace')


def videos(page):
    found = re.search(r'ytInitialData = (\{.*?\});</script>', page, re.S)
    if not found: raise Refused('no results on the page')
    out, text = [], lambda o: ''.join(r.get('text', '') for r in (o or {}).get('runs', []))
    def look(o):
        if isinstance(o, dict):
            v = o.get('videoRenderer')
            if v and v.get('ownerText'):
                url = v['ownerText']['runs'][0].get('navigationEndpoint', {}).get('browseEndpoint', {}).get('canonicalBaseUrl', '')
                if url.startswith('/@'):
                    out.append({'id': v['videoId'], 'title': text(v['title']), 'channel': text(v['ownerText']), 'handle': urllib.parse.unquote(url[2:]),
                                'when': (v.get('publishedTimeText') or {}).get('simpleText', '')})
            for x in o.values(): look(x)
        elif isinstance(o, list):
            for x in o: look(x)
    look(json.loads(found[1]))
    return out


def description(page):
    for key in (r'"attributedDescriptionBodyText":\{"content":("(?:[^"\\]|\\.)*")', r'"shortDescription":("(?:[^"\\]|\\.)*")'):
        found = re.search(key, page)
        if found: break
    links = [urllib.parse.unquote(x) for x in dict.fromkeys(re.findall(r'youtube\.com/redirect\?[^"]*?[?&;6]q=([^"\\&]+)', page))]
    return json.loads(found[1]) if found else '', links


def wanted(title):
    return bool(MATCH.search(title)) and not OTHER.search(title) and not OFFICIAL.search(title)


def read(video, about, links, rates, today):
    """The event for one stream, or None when it isn't a PUBG Mobile match with a real money prize."""
    plain = re.sub(r'#\S+', '', about)
    text = video['title'] + '\n' + plain
    if not GAME.search(video['title'] + '\n' + about) or OFFICIAL.search(video['title']) or 'pubgmobileofficial' in video['handle'].lower() or INDIA.search(text): return None
    if re.search(r'bgm[il1]\b|free ?fire', plain, re.I): return None
    if re.search(r'pubg ?:? ?(pc|battlegrounds)\b|battlegrounds plus|(only|sirf) pc\b', text, re.I): return None  # The computer game.
    where = place(text)
    money = prize(video['title'], where and where[1]) or prize(plain, where and where[1])
    if not money or money['c'] not in rates: return None
    dollars = money['a'] / rates[money['c']]
    if not SMALLEST <= dollars <= 50000: return None  # More than that is an official event or a misread number.
    name = re.sub(r'\s+', ' ', re.sub(r'[#@]\S+|[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]', ' ', video['title'])).strip(' |-–:')[:110]
    ways = contacts(plain, links)
    return {'name': name, 'prize': money, 'where': where, 'contacts': ways, 'about': plain.strip()[:900], 'seen': today}


def add(data, video, found, today):
    handle, known = video['handle'], None
    for org in data['orgs']:
        urls = {c['url'].rstrip('/') for c in org['contacts']}
        if org.get('youtube', '').lower() == handle.lower() or urls & {c['url'].rstrip('/') for c in found['contacts'] if 'facebook' not in c['url'] and 'instagram' not in c['url']}:
            known = org
            break
    channel = f'https://www.youtube.com/@{handle}'
    region, lang = (found['where'][0], found['where'][2]) if found['where'] else ('Worldwide', 'en')
    if not known:
        known = {'id': AUTO + handle, 'name': video['channel'][:60], 'regions': [region], 'about': 'Streams PUBG Mobile matches. Found by an automatic search, so nobody has checked it yet.',
                 'members': '', 'trust': 'UNPROVEN', 'why': [], 'contacts': [], 'logo': '', 'lang': lang, 'youtube': handle, 'added': today}
        data['orgs'].append(known)
    if known['id'].startswith(AUTO):
        known['contacts'] = found['contacts'] + [{'label': 'YouTube: ' + handle, 'url': channel}]
        known['why'] = [f'Last seen streaming on {dt.date.fromisoformat(today):%-d %b %Y}', 'Nobody has checked whether winners are really paid, so ask past winners before you pay']
        known['seen'] = today
    # An organiser added by hand already has its own line, and nobody wants to see the same tournament twice.
    if not known['id'].startswith(AUTO) and any(e['org'] == known['id'] and not e['id'].startswith(AUTO) for e in data['events']): return
    way = (known['contacts'] or [{'url': channel}])[0]['url']
    note = f"Streamed on YouTube this week. This round may be over already, so ask when the next one starts and if there is a slot.\n\n{found['about']}"
    event = {'id': AUTO + handle, 'name': found['name'], 'org': known['id'], 'orgName': known['name'], 'regions': known['regions'], 'start': '', 'end': '', 'regEnd': '',
             'ongoing': True, 'days': 0, 'prize': found['prize'], 'prizeText': '', 'fee': None, 'feeText': 'Not stated', 'register': way,
             'page': f"https://www.youtube.com/watch?v={video['id']}", 'about': note, 'results': [], 'logo': '', 'stages': [], 'sched': None, 'seen': today}
    data['events'] = [e for e in data['events'] if e['id'] != event['id']] + [event]


def prune(data, today):
    old = lambda x, days: x['id'].startswith(AUTO) and x.get('seen', today) < str(dt.date.fromisoformat(today) - dt.timedelta(days))
    data['events'] = [e for e in data['events'] if not old(e, KEEP_EVENT)]
    data['orgs'] = [o for o in data['orgs'] if not old(o, KEEP_ORG)]


SSP = 'https://sspstatify.com/tournaments'


def ssp(data, listed):
    """SSP Statify shows open registrations of many South Asian organisers, with exact prizes, fees and free slots."""
    data['events'] = [e for e in data['events'] if not e['id'].startswith('sspreg-')]
    if not any(o['id'] == 'sspreg' for o in data['orgs']):
        data['orgs'].append({'id': 'sspreg', 'name': 'SSP Statify open registrations', 'regions': ['Pakistan', 'Nepal', 'Bangladesh'], 'members': '',
            'about': 'Tournament site where South Asian organisers open their registration. Each tournament is run by its own organiser, SSP only hosts the page.',
            'contacts': [{'label': 'Open registrations', 'url': SSP}, {'label': 'WhatsApp: +92 317 7176144', 'url': 'https://wa.me/923177176144'}, {'label': 'Discord', 'url': 'https://discord.gg/t6Yg62F5xr'}],
            'trust': 'SOME', 'why': ['Keeps public results, team pages and a list of banned teams', 'The organiser pays the prize, not SSP, so ask past winners of that organiser first'],
            'logo': '', 'lang': 'ur', 'youtube': '', 'added': ''})
    india = dt.timezone(dt.timedelta(hours=5.5))
    for t in listed:
        amount, fee = (float(re.sub(r'[^0-9.]', '', str(t.get(k) or '')) or 0) for k in ('prizepool', 'entry'))
        if not t.get('canRegister') or amount < 10: continue
        first, last, closes = (dt.datetime.fromtimestamp(t[k] / 1000, india) for k in ('startAt', 'finishAt', 'regClosesAt'))
        # The site writes plain numbers. The currency is only certain when the split names it.
        split = ' '.join((t.get('prizeDist') or '').split())
        currency = next((c for c in ('NPR', 'BDT', 'INR') if c in split.upper()), 'PKR')
        clock = lambda x: x.strftime('%-d %B, %-I:%M %p')
        event = {'id': 'sspreg-' + t['id'], 'name': t['name'].strip().title() if t['name'].isupper() else t['name'].strip(), 'org': 'sspreg', 'orgName': t.get('organization') or 'SSP Statify',
            'regions': ['Pakistan', 'Nepal', 'Bangladesh'], 'start': str(first.date()), 'end': str(last.date()), 'regEnd': str(closes.date()), 'ongoing': False, 'days': (last.date() - first.date()).days + 1,
            'prize': {'a': amount, 'c': currency, 'k': 'total'}, 'prizeText': '', 'fee': {'a': 0 if t.get('feeFree') else fee, 'c': currency}, 'feeText': '' if t.get('feeFree') else 'per team',
            'register': SSP, 'page': SSP, 'results': [], 'logo': '', 'stages': [], 'sched': None,
            'about': f"Starts {clock(first)} Indian time. Registration closes {clock(closes)}. {t.get('slotsAvail')} of {t.get('totalSlots')} slots are free. Prizes: {split}. " + ('' if currency in split.upper() else f'The site does not name the currency, I took {currency}. ')
                     + ('You need a team login on the site. ' if t.get('requireLogin') != 'none' else '') + 'Ask if a team from your country can join before you pay.'}
        event['keep'] = [k for k in event if k != 'id']
        data['events'].append(event)


UNSTOP = 'https://unstop.com/api/public/opportunity/search-result?opportunity=all&per_page=30&oppstatus=open&searchTerm='


def unstop(data, listed, today):
    """Colleges post their BGMI events on Unstop, with prizes, fees and the last day to register."""
    data['events'] = [e for e in data['events'] if not e['id'].startswith('un-')]
    written = ' '.join(f"{e['register']} {e['page']}" for e in data['events'])
    for o in listed:
        number, about = str(o['id']), html.unescape(re.sub(r'<[^>]+>', ' ', o.get('details') or ''))
        if not re.search(r'bgmi|battlegrounds mobile india', f"{o['title']} {about}", re.I) or number in written: continue
        closes = ((o.get('regnRequirements') or {}).get('end_regn_dt') or '')[:10]
        if closes < today: continue
        written += ' ' + number
        college = ((o.get('organisation') or {}).get('name') or 'Unstop')[:80]
        cash = [p['cash'] for p in o.get('prizes') or [] if p.get('cash') and p.get('currencyCode') == 'INR']
        pays = [p['amount'] for p in o.get('payment_services') or [] if p.get('required')]
        if not any(x['id'] == 'bg-unstop' for x in data['orgs']):
            data['orgs'].append({'id': 'bg-unstop', 'name': 'College events on Unstop', 'regions': ['India'], 'members': '',
                'about': 'Unstop is the site where Indian colleges open registration for their events. Each event is run by its own college, Unstop only hosts the page.',
                'contacts': [{'label': 'BGMI events on Unstop', 'url': 'https://unstop.com/all-opportunities?searchTerm=bgmi'}],
                'trust': 'SOME', 'why': ['The college is named on each page', 'The college pays the prize, not Unstop, so ask the college before you travel'],
                'logo': '', 'lang': 'en', 'youtube': '', 'added': ''})
        data['events'].append({'id': 'un-' + number, 'name': re.sub(r'\s+', ' ', o['title']).strip()[:110], 'org': 'bg-unstop', 'orgName': college, 'regions': ['India'],
            'start': '', 'end': '', 'regEnd': closes, 'ongoing': True, 'days': 0, 'prize': {'a': sum(cash), 'c': 'INR', 'k': 'total'} if cash else None, 'prizeText': '',
            'fee': {'a': min(pays), 'c': 'INR'} if pays else None if o.get('isPaid') else {'a': 0, 'c': 'INR'},
            'feeText': 'or more, check if it is per team' if pays else 'Not stated' if o.get('isPaid') else '',
            'register': o['seo_url'], 'page': o['seo_url'], 'results': [], 'logo': '', 'stages': [], 'sched': None,
            'about': ('Played ' + ('online. ' if o.get('region') == 'online' else 'in person at the college, so check the travel cost. ') if o.get('region') else '')
                     + 'Many college events are only for students, so read who can join.\n\n' + re.sub(r'\s+', ' ', about).strip()[:700]})


def bgmi(today, now):
    data = json.load(open('bgmi.json', encoding='utf-8'))
    before = json.dumps(data, ensure_ascii=False)
    listed = []
    for q in ('bgmi', 'bgmi tournament', 'battlegrounds mobile india', 'esports'):
        listed += json.loads(get(UNSTOP + urllib.parse.quote(q), 'unstop.com'))['data']['data']
        time.sleep(2)
    unstop(data, listed, today)
    if json.dumps(data, ensure_ascii=False) == before: return
    data['checked'] = now.strftime('%Y-%m-%dT%H:%MZ')
    with open('bgmi.json', 'w', encoding='utf-8') as f: json.dump(data, f, ensure_ascii=False, indent=1)
    print(sum(e['id'].startswith('un-') for e in data['events']), 'more BGMI events on Unstop')


def names(orgs):
    """One search for each organiser added by hand, by its own name."""
    plain = (re.sub(r'\(.*?\)|,.*', '', o['name']).strip() for o in orgs if not o['id'].startswith(AUTO))
    return [f'"{n}" pubg mobile' for n in dict.fromkeys(plain) if len(n) > 4]


def main(count, start=None):
    data = json.load(open('data.json', encoding='utf-8'))
    now = dt.datetime.now(dt.timezone.utc)
    today = str((now + dt.timedelta(hours=5.5)).date())
    queries = [q for q in QUERIES if q.strip()]
    start = int(now.timestamp() // 1800) * PER_RUN if start is None else start
    seen, added, searched = set(), 0, 0
    turn, called = start // PER_RUN * NAMES_PER_RUN, names(data['orgs'])
    wanted_now = [queries[(start + i) % len(queries)] for i in range(min(count, len(queries)))] + [called[(turn + i) % len(called)] for i in range(min(NAMES_PER_RUN, len(called)))]
    try:
        for q in wanted_now:
            # The last part asks for videos of this week, newest first.
            page = get(f'https://www.youtube.com/results?hl=en&search_query={urllib.parse.quote(q)}&sp=CAISBAgDEAE%253D')
            searched += 1
            for video in videos(page):
                if video['handle'] in seen or not wanted(video['title']): continue
                seen.add(video['handle'])
                time.sleep(2)
                about, links = description(get(f"https://www.youtube.com/watch?hl=en&v={video['id']}"))
                found = read(video, about, links, data['rates'], today)
                if found:
                    add(data, video, found, today)
                    added += 1
                    print('+', video['handle'], '|', found['name'], '|', found['prize'], '|', [c['url'] for c in found['contacts']], flush=True)
            time.sleep(5)
    except Refused as error: print('YouTube said no, stopping:', error)
    except OSError as error: print('stopping:', error)
    try: ssp(data, json.loads(get('https://sspstatify.com/api/public/reg-tournaments-all', 'sspstatify.com')))
    except (Refused, OSError, ValueError, KeyError, TypeError) as error: print('SSP could not be read:', error)
    try: bgmi(today, now)
    except (Refused, OSError, ValueError, KeyError, TypeError) as error: print('Unstop could not be read:', error)
    # Additional public organizer pages; independent of the YouTube pass.
    from public_sources import refresh
    extra = refresh(data, now)
    print(extra, 'new public-source events', flush=True)
    prune(data, today)
    if searched or extra: data['checked'] = now.strftime('%Y-%m-%dT%H:%MZ')
    with open('data.json', 'w', encoding='utf-8') as f: json.dump(data, f, ensure_ascii=False, indent=1)
    print(searched, 'searches,', added, 'matches with a prize')


if __name__ == '__main__': main(int(sys.argv[1]) if len(sys.argv) > 1 else PER_RUN)
