"""Finds PUBG Mobile community tournaments and refreshes data.json. GitHub runs it every few hours."""
import asyncio, datetime as dt, json, os, re, sys, urllib.request
from playwright.async_api import async_playwright

SITE = 'https://pubgm.eu'
MONTHS = 'January February March April May June July August September October November December'.split()
MONTH = {m: i + 1 for i, m in enumerate(MONTHS)} | {m[:3]: i + 1 for i, m in enumerate(MONTHS)}
DATE = r'\d{1,2} (?:%s) 20\d\d' % '|'.join(MONTHS)
AMOUNT = r'(?:[$€£]\s?\d[\d.,]*|\d[\d.,]*\s?(?:[$€£₽]|USD|EUR|GBP|RUB|UC\b|euros?|dollars?))'
SYMBOLS = {'$': 'USD', '€': 'EUR', '£': 'GBP', '₽': 'RUB', 'EURO': 'EUR', 'EUROS': 'EUR', 'DOLLAR': 'USD', 'DOLLARS': 'USD'}
# Official KRAFTON events and training pages. This app is for community tournaments only.
SKIP = re.compile(r'pubg-mobile-(global|world|super|european-series|eu-series|campus|national)|pmgo|pmgc|pmwc|pmsl|'
                  r'pmco-|esports-nations|enc-training|weu-influencer|bgmi|bgis|national-team')
REGIONS = {'west_europe': 'Europe', 'east_europe': 'Europe', 'europe_eu': 'Europe', 'turkey': 'Türkiye', 'mena': 'Middle East',
           'middle_east': 'Middle East', 'africa': 'Africa', 'south_asia': 'Asia', 'asia': 'Asia', 'south_east_asia': 'Asia',
           'southeast_asia': 'Asia', 'cis': 'Central Asia', 'central_asia': 'Central Asia', 'north_america': 'Americas',
           'south_america': 'Americas', 'global': 'Worldwide', 'international': 'Worldwide'}
HOSTS = [('discord', 'Discord'), ('t.me', 'Telegram'), ('tiktok', 'TikTok'), ('instagram', 'Instagram'), ('youtu', 'YouTube'),
         ('facebook', 'Facebook'), ('twitch', 'Twitch'), ('kick.com', 'Kick'), ('wa.me', 'WhatsApp'), ('x.com', 'X'), ('twitter', 'X')]


def key(url): return url.rstrip('/').split('~')[-1]


def iso(text):
    day, month, year = text.split()
    return f'{year}-{MONTH[month]:02d}-{int(day):02d}'


def money(text):
    """'€200' or '200 EUR' -> {'a': 200, 'c': 'EUR'}"""
    number = re.search(r'\d[\d.,]*', text)
    if not number: return None
    digits = number[0].rstrip('.,')
    digits = re.sub(r'[.,](?=\d{3}(?!\d))', '', digits).replace(',', '.')
    unit = (text[:number.start()] + text[number.end():]).strip(' .,').upper().split()
    unit = unit[0] if unit else ''
    return {'a': float(digits), 'c': SYMBOLS.get(unit, unit or 'USD')}


def prize(title, about, results):
    for pattern in (r'(?:prize[ -]?pools?|preisgeld|total prize|priz\w*pool)[^\n\d€$£]{0,40}(' + AMOUNT + ')',
                    r'(' + AMOUNT + r')[ -]*(?:total )?(?:prize[ -]?pool|in prizes|pool\b)',
                    r'(?:total of|cash prizes!?)\s*(' + AMOUNT + ')'):
        found = re.search(pattern, about, re.I)
        if found: return money(found[1]) | {'k': 'total'}
    found = re.search(AMOUNT, title)
    if found: return money(found[0]) | {'k': 'total'}
    found = re.search(r'(?:event|tour|cup)\W{0,3}(' + AMOUNT + ')', about[:300], re.I)
    if found: return money(found[1]) | {'k': 'total'}
    if results and results[0]['prize']: return money(results[0]['prize']) | {'k': 'first'}
    return None


def fee(about):
    found = re.search(r'(?:entry(?: fee)?|input|fee)\s*:?\s*(' + AMOUNT + ')', about, re.I)
    if found: return money(found[1])
    if re.search(r'free[ -]entry|entry[^\n]{0,12}free|free (?:to|tournament|participation|registration)|kostenlos|gratuit', about, re.I):
        return {'a': 0, 'c': 'USD'}
    return None


def schedule(text, start_year):
    """The Schedule tab lists every day. Returns [{'d': first day, 'e': last day, 'n': stage}]."""
    stages, year, last_month = [], start_year, 0
    text = text.split('Tournament Schedule', 1)[-1].split('© 20')[0]
    for block in re.split(r'\n(?:MON|TUES|WEDNES|THURS|FRI|SATUR|SUN)DAY\n', text)[1:]:
        lines = [x.strip() for x in block.split('\n') if x.strip()]
        day = re.fullmatch(r'(\d{1,2}) ([A-Z][a-z]{2})', lines[0]) if lines else None
        if not day: continue
        month = MONTH[day[2]]
        if last_month == 12 and month == 1: year += 1
        last_month = month
        date = f'{year}-{month:02d}-{int(day[1]):02d}'
        for line in lines[1:]:
            if re.fullmatch(r'CW \d+|No events|View Results|Register Now|Registration(?: Opens| Closes)?|Tournament Stage|Day \d+ of \d+|\+\d+ more', line): continue
            same = next((s for s in stages if s['n'] == line and s['e'] == str(dt.date.fromisoformat(date) - dt.timedelta(1))), None)
            if same: same['e'] = date
            else: stages.append({'d': date, 'e': date, 'n': line})
    return stages[:40]


def times(about):
    """'Every Sunday @20:00 CET' or 'daily at 16 / 20 / 23 CET' -> a repeating schedule."""
    found = re.search(r'((?:\d{1,2}(?:[:.]\d\d)?\s*(?:/|,|&|and)?\s*){1,4})\s*(CEST|CET|MSK|МСК|TRT|GMT|UTC)\b', about)
    if not found: return None
    clock = [f'{int(h):02d}:{m or "00"}' for h, m in re.findall(r'(\d{1,2})(?:[:.](\d\d))?', found[1]) if int(h) < 24]
    zone = {'CEST': 'Europe/Berlin', 'CET': 'Europe/Berlin', 'MSK': 'Europe/Moscow', 'МСК': 'Europe/Moscow', 'TRT': 'Europe/Istanbul'}.get(found[2], 'UTC')
    near = about[max(0, found.start() - 90):found.end() + 30].lower()
    days = [d for d in ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun') if re.search(r'\b' + d + r'\w*day', near)]
    on = 'daily' if re.search(r'daily|every ?day|each day', near) else ','.join(days) if days and re.search(r'every|scrim', near) else ''
    return {'times': clock[:4], 'zone': zone, 'on': on} if clock else None


def parse(url, page, orgs):
    main, details, plan = page['main'], page['details'], page['plan']
    slug = url.split('/')[-1].split('~')[0]
    owner = next((key(h) for h, _ in page['links'] if '/communities/' in h), '')
    info = details.split('Tournament Information')[-1].split('© 20')[0] if 'Tournament Information' in details else ''
    about = re.sub(r'\n{3,}', '\n\n', re.sub(r'\*\*|^#+ ', '', info.split('Description\n', 1)[1], flags=re.M)).strip() if 'Description\n' in info else ''
    name = next((l.split('›', 1)[1] for l in main.split('\n') if l.startswith('Tournaments›')), slug.replace('-', ' ')).strip()
    def date(label):
        found = re.search(label + r'\n(' + DATE + ')', info)
        return iso(found[1]) if found else ''
    results = [{'team': m[1].strip(), 'prize': m[2]} for m in re.finditer(
        r'\n\d+\n(?:🥇|🥈|🥉)?\n?\t?\n([^\n]+)\n(?:[^\n]*\n)?([\d.,]+ (?:USD|EUR|UC|GBP|TRY|RUB))\n', main)][:5]
    if not results:
        results = [{'team': m.strip(), 'prize': ''} for m in re.findall(r'\n\d+\n(?:🥇|🥈|🥉)\n\t\n([^\n]+)\n', main)][:3]
    closed = 'for this tournament is closed' in main + details
    opens, ends = date('Registration Start'), date('Registration End')
    days = sorted(iso(d) for d in re.findall(DATE, main))
    stages = schedule(plan, int((opens or days[0] if opens or days else '2026')[:4]))
    if stages: days = sorted({s['d'] for s in stages} | {s['e'] for s in stages})
    won = prize(name, about, results)
    repeat = times(about)
    open_days = not days or days[-1] >= str(dt.date.today())
    link = next((h for h, n in page['links'] if n in ('Registration', 'Register Now') and 'pubgm.eu' not in h), '')
    if 'discord.com/channels/' in link or not link:  # Opens only for members, so send people to the invite instead.
        link = next((c['url'] for c in (orgs.get(owner) or {}).get('contacts', []) if 'discord.gg' in c['url']), link)
    if name == (orgs.get(owner) or {}).get('name'): name += ' event'
    return {'id': key(url), 'name': name, 'org': owner, 'orgName': (orgs.get(owner) or {}).get('name', ''),
            'regions': (orgs.get(owner) or {}).get('regions', ['Europe']), 'start': days[0] if days else '', 'end': days[-1] if days else '',
            'regEnd': '' if closed else ends, 'ongoing': not closed and not ends and open_days and 'Register Now' in main,
            'days': (dt.date.fromisoformat(days[-1]) - dt.date.fromisoformat(days[0])).days + 1 if days else 0,
            'prize': won, 'fee': fee(about), 'register': link, 'page': url, 'about': about[:1500], 'results': results,
            'logo': page['logo'], 'stages': stages, 'sched': repeat}


def parse_org(url, page):
    lines = page['main'].split('Communities›', 1)[-1].split('\n')
    if len(lines) < 5: return None
    if len(lines[1].strip()) <= 2: del lines[1]
    regions = list(dict.fromkeys(REGIONS[r.strip()] for r in lines[2].split(',') if r.strip() in REGIONS)) or ['Europe']
    about = re.search(r'\nAbout\n(.*?)(?:\nConnect With Us|\nOrganized Tournaments|\nCommunity Information)', page['main'], re.S)
    contacts, seen = [], set()
    for link, _ in page['links']:
        host = next((n for h, n in HOSTS if h in link), None)
        if not host or link in seen or 'pubgmobile.com' in link: continue
        seen.add(link)
        contacts.append({'label': f"{host}: {re.sub(r'[?].*', '', link).rstrip('/').split('/')[-1]}", 'url': link})
    contacts.append({'label': 'Page on pubgm.eu', 'url': url})
    return {'id': key(url), 'name': lines[1].strip(), 'regions': regions, 'about': about[1].replace('**', '').strip()[:900] if about else '',
            'members': '', 'trust': 'UNPROVEN', 'why': ['New here. I found no finished cash tournament with results'], 'contacts': contacts, 'logo': page['logo']}


async def read(browser, url, event):
    context = await browser.new_context(timezone_id='UTC')
    page = await context.new_page()
    async def only_text(route):
        ok = route.request.resource_type not in ('image', 'media', 'font') and re.search(r'pubgm\.eu|euroelite', route.request.url)
        await (route.continue_() if ok else route.abort())
    await page.route('**/*', only_text)
    try:
        await page.goto(url, wait_until='domcontentloaded', timeout=25000)
        await page.wait_for_function("e => { const t = document.body.innerText; return e ? t.includes('Details') && t.includes('Schedule') : t.length > 420 }", arg=event, timeout=15000)
        await page.wait_for_timeout(1000)
        text = lambda: page.evaluate('document.body.innerText')
        links = lambda: page.evaluate("[...document.links].map(a => [a.href, a.innerText.trim().slice(0, 60)])")
        logo = await page.evaluate("""([...document.images].map(i => i.src).find(s => s.includes('/uploads/'))) || ''""")
        out = {'main': await text(), 'details': '', 'plan': '', 'links': await links(), 'logo': logo}
        if event:
            for name, field in (('Details', 'details'), ('Schedule', 'plan')):
                await page.get_by_text(name, exact=True).first.click(timeout=4000)
                await page.wait_for_timeout(700)
                out[field] = await text()
                out['links'] += await links()
        return out
    finally:
        await context.close()


async def read_all(browser, urls, event):
    pages, queue = {}, list(urls)
    async def worker():
        while queue:
            url = queue.pop(0)
            for _ in range(2):
                try:
                    pages[url] = await read(browser, url, event)
                    break
                except Exception as error:
                    print('retry', url[-60:], str(error)[:70].replace('\n', ' '))
    await asyncio.gather(*(worker() for _ in range(4)))
    return pages


async def listing(browser, path):
    page = await browser.new_page()
    await page.goto(f'{SITE}/{path}', wait_until='domcontentloaded', timeout=30000)
    await page.wait_for_selector(f'a[href*="/{path}/"]', timeout=20000)
    await page.wait_for_timeout(1500)
    urls = await page.evaluate(f"""[...document.links].map(a => a.href).filter(h => h.includes('/{path}/') && h.includes('~'))""")
    logos = await page.evaluate("""Object.fromEntries([...document.links].filter(a => a.querySelector('img[src*="/uploads/"]')).map(a => [a.href, a.querySelector('img').src]))""")
    await page.close()
    return list(dict.fromkeys(urls)), logos


def rates(old):
    try:
        with urllib.request.urlopen('https://open.er-api.com/v6/latest/USD', timeout=20) as r: found = json.load(r)['rates']
        return {c: found[c] for c in ('USD', 'INR', 'EUR', 'GBP', 'RUB', 'TRY', 'PKR', 'NPR', 'BDT', 'UZS', 'KZT', 'ETB', 'NGN', 'ZAR', 'MNT', 'IDR', 'MYR', 'EGP', 'SAR', 'AED', 'LKR', 'KGS', 'UAH', 'QAR', 'IQD', 'PHP', 'BRL', 'KWD', 'BHD', 'OMR', 'THB') if c in found}
    except Exception as error:
        print('rates kept', error)
        return old


async def main():
    data = json.load(open('data.json', encoding='utf-8'))
    today = str(dt.datetime.now(dt.timezone.utc).date())
    orgs = {o['id']: o for o in data['orgs']}
    events = {e['id']: e for e in data['events']}
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get('CHROME'), args=['--disable-dev-shm-usage', '--disable-gpu'])
        found = [u for u in (await listing(browser, 'tournaments'))[0] if not SKIP.search(u)]
        # New tournaments, plus known ones that are still open or finished in the last week.
        week = str(dt.date.fromisoformat(today) - dt.timedelta(7))
        live = [e['page'] for e in events.values() if 'pubgm.eu/tournaments/' in e.get('page', '') and
                (e['ongoing'] or e['regEnd'] >= today or e['end'] >= week or '--all' in sys.argv)]
        urls = list(dict.fromkeys([u for u in found if key(u) not in events] + live))
        pages = await read_all(browser, urls, True)
        owners = {h for page in pages.values() for h, _ in page['links'] if '/communities/' in h and key(h) not in orgs and 'krafton' not in h}
        for url, page in (await read_all(browser, owners, False)).items():
            org = parse_org(url, page)
            if org and not re.match(r'SSP\b', org['name']): orgs[org['id']] = org | {'added': dt.date.today().isoformat()}
        for url, logo in (await listing(browser, 'communities'))[1].items():
            if key(url) in orgs: orgs[key(url)]['logo'] = logo
        await browser.close()
    if not pages: sys.exit('The site gave no pages, so data.json was left as it is.')
    for url, page in pages.items():
        new = parse(url, page, orgs)
        old = events.get(new['id'], {})
        # Hand-checked fields win over what the page says.
        events[new['id']] = new | {k: v for k, v in old.items() if k in old.get('keep', []) or k == 'keep'}
    data['events'] = [e for e in events.values() if e['org'] in orgs or not e['org'] or e['orgName']]
    data['orgs'] = list(orgs.values())
    data['rates'] = rates(data.get('rates', {}))
    data['checked'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
    with open('data.json', 'w', encoding='utf-8') as f: json.dump(data, f, ensure_ascii=False, indent=1)
    print('read', len(pages), 'pages; now', len(data['events']), 'events and', len(data['orgs']), 'organisers')

if __name__ == '__main__': asyncio.run(main())
