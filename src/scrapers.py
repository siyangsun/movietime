"""Showtime scrapers, one per theater website.

Every parser is a pure function of the downloaded page (so it can be tested
offline) and returns "showings": one dict per screening.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from html import unescape
from string import capwords
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

NYC = ZoneInfo('America/New_York')
DAYS_AHEAD = 14

FORMAT = r'(?:DCP|35mm|70mm|16mm|4K[\w ]*|Open Caption(?:s|ed|ing)?|OC)'
SUFFIXES = [rf'\s*[\[\(]\s*({FORMAT})\s*[\]\)]$', rf'\s+(?:in|on|-|–)\s+({FORMAT})$']


def today_nyc():
    return datetime.now(NYC).date()


def split_title(raw):
    """'Carol [DCP]' -> ('Carol', 'DCP')"""
    title, formats = ' '.join(raw.split()), []
    found = True
    while found:
        found = False
        for pattern in SUFFIXES:
            match = re.search(pattern, title, re.I)
            if match:
                formats.insert(0, match.group(1))
                title, found = title[:match.start()].strip(), True
    if title.isupper():
        title = capwords(title)
    return title, ', '.join(formats)


# --- Event tags, shared by every theater --------------------------------------

EVENTS = {'Q&A': r'Q\s?&\s?A', 'Intro': r'\b(?:introduced by|introduction (?:by|from)|extended intro)\b',
          'Special': r'\bspecial (?:screening|event)\b'}
MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
# The \w* tails forgive typos such as "Januarty".
MONTH_DAY = (r'\b(jan\w*|feb\w*|mar(?:ch)?|apr\w*|may|june?|july?|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)'
             r'\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b')


def nearest_date(month, number, around):
    """The year that puts month/number closest to `around` (None if no such date)."""
    options = []
    for year in (around.year - 1, around.year, around.year + 1):
        try:
            options.append(date(year, month, number))
        except ValueError:
            pass
    return min(options, key=lambda d: abs(d - around), default=None)


def event_tags(text, day):
    """Tags from a free-text note that apply on `day`.

    A note naming dates only counts on those dates ("through 12/31": up to then).
    """
    tags = [tag for tag, pattern in EVENTS.items() if re.search(pattern, text, re.I)]
    if not tags:
        return []
    named = [(MONTHS.index(m[:3].lower()) + 1, int(n)) for m, n in re.findall(MONTH_DAY, text, re.I)]
    named += [(int(m), int(n)) for m, n in re.findall(r'\b(\d{1,2})/(\d{1,2})\b', text)]
    dates = [d for d in (nearest_date(m, n, day) for m, n in named if 1 <= m <= 12) if d]
    if dates:
        applies = day <= max(dates) if re.search(r'\bthrough\b', text, re.I) else day in dates
        if not applies:
            return []
    return tags


def add_events(record, notes):
    """Merge tags from each note (judged separately) into record['event']."""
    day = date.fromisoformat(record['start'][:10])
    found = record['event'].split(', ') if record.get('event') else []
    for note in notes:
        found += [tag for tag in event_tags(note, day) if tag not in found]
    if found:
        record['event'] = ', '.join(dict.fromkeys(found))


def showing(theater, raw_title, day, clock, url, **extra):
    """clock is '7:30pm', '7:30 PM' or 24h '19:30'."""
    clock = clock.replace(' ', '').upper()
    fmt = '%I:%M%p' if clock.endswith('M') else '%H:%M'
    start = datetime.combine(day, datetime.strptime(clock, fmt).time())
    title, suffix = split_title(raw_title)
    events = extra.pop('events', [])
    notes = {}
    for note in f"{suffix}, {extra.pop('format', '')}".split(', '):
        if re.fullmatch(r'OC|Open Caption\w*', note, re.I):
            note = 'Open Captions'
        note = re.sub(r'(\d+)mm\b', r'\1mm', note, flags=re.I)
        if event_tags(note, day):  # e.g. a "Q&A to follow" amenity
            events = [*events, note]
        elif note:
            notes.setdefault(note.lower(), note)
    notes = ', '.join(notes.values())
    if extra.get('director'):
        extra['director'] = ' '.join(extra['director'].split())
    record = {'theater': theater, 'title': title, 'start': start.isoformat(timespec='minutes'),
              'url': url, 'format': notes, **{k: v for k, v in extra.items() if v}}
    add_events(record, events)
    return record


def soup(html):
    return BeautifulSoup(html, 'html.parser')


# --- Film pages, shared by Film Forum, IFC and Nitehawk ------------------------

# All three label their credits, e.g. "Director\nName", "Starring: A, B", "Run Time: 120 min".
LABELS = {
    'director': r'^(?:Directed by\s|Directors?(?::\s|:?\n))\s*(.{3,80})$',
    'cast': r'^(?:Starring:?\s|Cast(?::\s|:?\n))\s*(.{3,300})$',
    'year': r'(?:^(?:Release )?Year:?\s+|^.*,\s*(?=(?:19|20)\d\d\nDirected by))((?:19|20)\d\d)$',
    'runtime': r'(?:Run(?:ning)? Time:?|Approx\.)\s*(\d{2,3})\s*min',
}
IFC_NOTE = r'(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) \w{3} \d{1,2}:'


def names(text):
    """'A, B AND C' -> up to three tidy names."""
    parts = (' '.join(n.split()) for n in re.split(r',| and | AND ', unescape(text)))
    return [capwords(n) if n.isupper() else n for n in parts if n][:3]


def parse_film_page(html):
    page = soup(html)
    image = page.find('meta', property='og:image')
    description = page.find('meta', attrs={'name': 'description'})
    for tag in page(['script', 'style']):
        tag.decompose()
    lines = (' '.join(line.split()) for line in page.get_text('\n').split('\n'))
    text = '\n'.join(line for line in lines if line)
    found = {'poster': image['content'] if image else ''}
    for field, pattern in LABELS.items():
        match = re.search(pattern, text, re.M | re.I)
        found[field] = match.group(1).strip(' .,') if match else ''
    if found['director'].isupper():
        found['director'] = capwords(found['director'])
    found['cast'] = names(found['cast'])
    found['runtime'] = int(found['runtime']) if found['runtime'] else None
    # IFC puts dated event notes ("Thu Dec 17: Q&A ...") in the page description.
    about = description.get('content', '') if description else ''
    found['events'] = [n for n in re.split(rf'(?={IFC_NOTE})', about) if re.match(IFC_NOTE, n)]
    return {k: v for k, v in found.items() if v}


def add_film_details(showings):
    """Fill what the listing lacked from each film's own page (fetched once per film)."""
    def fetch(url):
        try:
            return url, parse_film_page(get(url).text)
        except requests.RequestException as error:
            print(f'  no film page {url}: {error}')
            return url, {}

    with ThreadPoolExecutor(4) as pool:
        pages = dict(pool.map(fetch, {s['film_url'] for s in showings}))
    for s in showings:
        details = dict(pages[s['film_url']])
        add_events(s, details.pop('events', []))
        for field, value in details.items():
            s.setdefault(field, value)
    return showings


# --- Film Forum -------------------------------------------------------------

def parse_film_forum(html, today):
    out = []
    for offset in range(DAYS_AHEAD):
        tab = soup(html).find(id=f'tabs-{offset}')
        if not tab:
            continue
        day = today + timedelta(days=offset)
        marker = re.search(rf'id="tabs-{offset}">\s*<!--\s*(\d+)\s*-->', html)
        if marker and int(marker.group(1)) != day.day:
            raise ValueError(f'tab {offset} is for day {marker.group(1)}, expected {day}')
        for p in tab.find_all('p'):
            link = p.select_one('strong a')
            if not link:
                continue
            alert = p.select_one('.alert')
            for span in p.find_all('span'):
                match = re.match(r'(\d{1,2}):(\d\d)\s*(?:\((.+?)\))?$', span.get_text(strip=True))
                if not match:
                    continue
                hour, minute, note = int(match.group(1)), match.group(2), match.group(3)
                # ponytail: the site omits am/pm; 10 and 11 are morning, everything else pm.
                suffix = 'am' if hour in (10, 11) else 'pm'
                out.append(showing('Film Forum', link.get_text(), day, f'{hour}:{minute}{suffix}',
                                   link['href'], film_url=link['href'], format=note or '',
                                   events=[alert.get_text()] if alert else []))
    return out


# --- IFC Center -------------------------------------------------------------

def nearest_year(month_day, today):
    """'Fri Jan 1' seen on Dec 30 belongs to next year."""
    text = month_day.split(None, 1)[1]
    options = [datetime.strptime(f'{text} {y}', '%b %d %Y').date()
               for y in (today.year - 1, today.year, today.year + 1)]
    return min(options, key=lambda d: abs(d - today))


def parse_ifc(html, today):
    out = []
    for block in soup(html).select('.daily-schedule'):
        heading = block.h3.get_text(strip=True) if block.h3 else ''
        if not re.fullmatch(r'\w{3} \w{3} \d{1,2}', heading):  # skips "Coming Soon"
            continue
        day = nearest_year(heading, today)
        for item in block.select('ul > li'):
            link = item.select_one('.details h3 a')
            if not link:
                continue
            image = item.find('img')
            for ticket in item.select('ul.times a'):
                out.append(showing('IFC Center', link.get_text(strip=True), day,
                                   ticket.get_text(strip=True), ticket['href'].strip(),
                                   film_url=link['href'], poster=image and image.get('src')))
    return out


# --- Metrograph -------------------------------------------------------------

def parse_metrograph(html, today):
    out = []
    for block in soup(html).select('[id^=calendar-list-day-]'):
        stamp = re.search(r'\d{4}-\d\d-\d\d$', block['id'])
        if not stamp:
            continue
        day = date.fromisoformat(stamp.group())
        for item in block.select('.item'):
            link = item.select_one('h4 a.title')
            if not link:
                continue
            meta = item.select_one('.film-metadata')
            parts = [p.strip() for p in meta.get_text().split('/')] if meta else []
            info = {'film_url': link['href']}
            # "Todd Haynes / 2015 / 118min / DCP"
            years = [i for i, p in enumerate(parts) if re.fullmatch(r'\d{4}', p)]
            if years:
                info['year'] = parts[years[0]]
                info['director'] = ' / '.join(parts[:years[0]])
                info['runtime'] = next((int(p[:-3]) for p in parts if re.fullmatch(r'\d+min', p)), None)
            image = item.find('img')
            info['poster'] = image and image.get('src')
            info['events'] = [e.get_text(' ') for e in item.select('.film-description')]
            for button in item.select('.showtimes a'):
                clock = button.get_text(strip=True)
                if not re.fullmatch(r'\d{1,2}:\d\d[ap]m', clock):
                    continue
                out.append(showing('Metrograph', link.get_text(strip=True), day, clock,
                                   button.get('href') or link['href'],
                                   sold_out='sold_out' in button.get('class', []), **info))
    return out


# --- Nitehawk ---------------------------------------------------------------

def nitehawk_day_urls(html):
    return {a['data-date']: a['href'] for a in soup(html).select('a.date-box[data-date]')}


def parse_nitehawk(html, day):
    out = []
    for item in soup(html).select('li.show-container'):
        title = item.select_one('.show-title')
        link = item.select_one('a.overlay-link')
        if not title or not link:
            continue
        film_url = link['href'].split('?')[0]
        thumb = item.select_one('.show-thumbnail')
        image = re.search(r'url\((.+?)\)', thumb.get('style', '')) if thumb else None
        for button in item.select('.showtime'):
            clock = re.search(r'\d{1,2}:\d\d\s*[ap]m', button.get_text(), re.I)
            if clock:
                out.append(showing('Nitehawk Cinema Prospect Park', title.get_text(strip=True), day,
                                   clock.group(), button.get('href') or film_url,
                                   film_url=film_url, sold_out='sold-out' in button['class'],
                                   poster=image and image.group(1)))
    return out


# --- Angelika (Reading Cinemas API) -----------------------------------------

ANGELIKA = {  # API cinema id -> (our name, URL alias)
    '0000000005': ('Angelika Film Center', 'nyc'),
    '0000000004': ('Village East by Angelika', 'villageeast'),
}


def parse_angelika(payload, cinema_id):
    theater, alias = ANGELIKA[cinema_id]
    base = f'https://angelikafilmcenter.com/{alias}'
    out = []
    for movie in payload['data']:
        info = {
            'director': unescape(movie.get('director') or '').strip(),
            'cast': names(movie.get('cast') or ''),
            'runtime': int(movie['length']) if str(movie.get('length', '')).isdigit() else None,
            'poster': movie.get('poster_image'),
            'film_url': f"{base}/movies/details/{movie['movieSlug']}",
            'rated': (movie.get('ratingDescription') or '').strip(),
        }
        about = soup(f"{movie.get('extraInfo') or ''}\n{movie.get('extra_info') or ''}").get_text(' ')
        for showdate in movie.get('showdates', []):
            for showtype in showdate['showtypes']:
                for s in showtype['showtimes']:
                    day, clock = s['date_time'][:10], s['date_time'][11:16]
                    notes = [showtype.get('type', ''), *showtype.get('amenities', [])]
                    out.append(showing(
                        theater, movie['name'], date.fromisoformat(day), clock,
                        f"{base}/sessions/{s['id']}/{s['ScheduledFilmId']}",
                        format=', '.join(n for n in notes if n.lower() not in ('', 'standard', '2d')),
                        events=[about],
                        sold_out=s.get('soldout'), **info))
    return out


# --- Film at Lincoln Center -------------------------------------------------

LINCOLN_VENUES = {
    'Walter Reade Theater': 'Film at Lincoln Center - Walter Reade',
    'Francesca Beale Theater': 'Film at Lincoln Center - EBM',
    'Howard Gilman Theater': 'Film at Lincoln Center - EBM',
}


def parse_lincoln(payload):
    out = []
    for film in payload['films']:
        for s in film['showtimes']:
            theater = LINCOLN_VENUES.get(s['venue'])
            if theater:
                out.append(showing(
                    theater, film['title'], date.fromisoformat(s['date']), s['time'], s['ticketsUrl'],
                    film_url=f"https://www.filmlinc.org/films/{film['slug']}/",
                    format='OC' if s.get('openCaptions') else '',
                    sold_out=not s.get('available', True) and s.get('status') != 'standby',
                    standby=s.get('status') == 'standby',
                    events=['special event'] if s.get('specialEvent') else []))
    return out


# --- Fetching ---------------------------------------------------------------

session = requests.Session()
session.headers['User-Agent'] = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
                                 '(KHTML, like Gecko) Chrome/120.0 Safari/537.36')
# Timeouts, dropped connections and temporary server errors get three more tries.
session.mount('https://', HTTPAdapter(max_retries=Retry(
    total=3, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504))))


def get(url, **kwargs):
    response = session.get(url, timeout=30, **kwargs)
    response.raise_for_status()
    return response


def fetch_film_forum(today):
    return add_film_details(parse_film_forum(get('https://filmforum.org/now_playing').text, today))


def fetch_metrograph(today):
    return parse_metrograph(get('https://metrograph.com/nyc/').text, today)


def fetch_ifc(today):
    return add_film_details(parse_ifc(get('https://www.ifccenter.com/').text, today))


def fetch_nitehawk(today):
    first = get('https://nitehawkcinema.com/prospectpark/').text
    out = []
    for day, url in nitehawk_day_urls(first).items():
        try:
            out += parse_nitehawk(get(url).text, date.fromisoformat(day))
        except requests.RequestException as error:  # keep the days that did load
            print(f'  no Nitehawk page for {day}: {error}')
    return add_film_details(out)


def fetch_angelika(cinema_id):
    def fetch(today):
        # The website gives every anonymous visitor this token.
        api = 'https://production-api.readingcinemas.com'
        token = get(f'{api}/settings/6').json()['data']['settings']['token']
        payload = get(f'{api}/films', headers={'Authorization': f'Bearer {token}'},
                      params={'countryId': 6, 'cinemaId': cinema_id, 'status': 'nowShowing'}).json()
        return parse_angelika(payload, cinema_id)
    return fetch


def fetch_lincoln(today):
    return parse_lincoln(get('https://api.filmlinc.org/showtimes').json())


# name shown on the site -> fetcher. Lincoln Center's one feed covers two venues.
SOURCES = {
    'Angelika Film Center': fetch_angelika('0000000005'),
    'Village East by Angelika': fetch_angelika('0000000004'),
    'Film Forum': fetch_film_forum,
    'Nitehawk Cinema Prospect Park': fetch_nitehawk,
    'Metrograph': fetch_metrograph,
    'IFC Center': fetch_ifc,
    'Film at Lincoln Center': fetch_lincoln,
}
THEATERS = [n for n in SOURCES if n != 'Film at Lincoln Center'] + sorted(set(LINCOLN_VENUES.values()), reverse=True)


# Fewer days than this suggests a site only partly parsed. Nitehawk only publishes about 3.
MIN_DAYS = {'Nitehawk Cinema Prospect Park': 2}
DEFAULT_MIN_DAYS = 3


def check(showings):
    """Returns (theaters with nothing, theaters with suspiciously few days).

    Checked per theater, not per source: one Lincoln Center feed covers two.
    """
    days = {theater: set() for theater in THEATERS}
    for s in showings:
        days[s['theater']].add(s['start'][:10])
    missing = [t for t, found in days.items() if not found]
    thin = [t for t, found in days.items() if 0 < len(found) < MIN_DAYS.get(t, DEFAULT_MIN_DAYS)]
    return missing, thin


def scrape_all(today=None):
    """Returns the showings within DAYS_AHEAD from every source that works."""
    today = today or today_nyc()
    last = (today + timedelta(days=DAYS_AHEAD)).isoformat()
    showings = []
    for name, fetch in SOURCES.items():
        try:
            found = [s for s in fetch(today) if today.isoformat() <= s['start'][:10] < last]
        except Exception as error:  # one broken site must not stop the others
            print(f'ERROR {name}: {error!r}')
            found = []
        print(f'{name}: {len(found)} showings')
        showings += found
    return showings
