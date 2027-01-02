"""Scrape every theater and write the static site to docs/.

Exits non-zero, writing nothing, if no showtimes at all were found, so the
previously deployed site stays up.
"""
import os
import re
import shutil
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

import posters
import scrapers
import tmdb

ROOT = Path(__file__).resolve().parent.parent
FILM_FIELDS = ('poster', 'director', 'cast', 'year', 'runtime', 'rated', 'film_url')


# Filter button labels; anything not listed shows its full name.
SHORT_NAMES = {
    'Angelika Film Center': 'Angelika', 'Village East by Angelika': 'Village East',
    'Nitehawk Cinema Prospect Park': 'Nitehawk', 'IFC Center': 'IFC',
    'Film at Lincoln Center - Walter Reade': 'Walter Reade', 'Film at Lincoln Center - EBM': 'EBM',
}


def safe_url(url):
    """Scraped links end up in href/src, so only let web URLs through."""
    return url if url and url.startswith(('https://', 'http://')) else ''


def group_films(showings):
    """One entry per film, merging the same title across theaters."""
    films = {}
    for s in showings:
        key = re.sub(r'\W', '', s['title']).lower()
        film = films.get(key)
        # Same title, clearly different year: a remake, keep them apart.
        if film and s.get('year') and film.get('year') and abs(int(s['year']) - int(film['year'])) > 1:
            key += s['year']
            film = films.get(key)
        if not film:
            film = films[key] = {'showings': [], 'titles': Counter()}
        for field in FILM_FIELDS:
            if s.get(field) and not film.get(field):
                film[field] = s[field]
        # Film Forum shouts its titles, so other theaters' casing wins.
        film['titles'][s['title']] += 1 if s['theater'] == 'Film Forum' else 1000
        film['showings'].append(s)
    for film in films.values():
        film['title'] = film.pop('titles').most_common(1)[0][0]
        film['showings'].sort(key=lambda s: (s['start'], s['theater']))
    return sorted(films.values(), key=lambda f: re.sub(r'^(the|a|an) ', '', f['title'].lower()))


def clock(start):
    return datetime.fromisoformat(start).strftime('%I:%M %p').lstrip('0').lower()


def day_label(day):
    d = date.fromisoformat(day)
    return f'{d:%a %b} {d.day}'


# Formats and events worth filtering on, in menu order.
TAGS = ('35mm', '70mm', '16mm', 'Q&A', 'Intro', 'Special', 'Open Captions')


def tags(s):
    found = f"{s.get('format', '')}, {s.get('event', '')}".split(', ')
    return [t for t in TAGS if t in found]


def end_minutes(s, runtime):
    """Minutes from the start day's midnight to the film's end (past 1440 is next day), or None.

    ponytail: listed runtime only, so trailers make the real end later.
    """
    if not str(runtime or '').isdigit() or not int(runtime):
        return None
    start = datetime.fromisoformat(s['start'])
    return start.hour * 60 + start.minute + int(runtime)


def clock_minutes(minutes):
    return clock(f'2000-01-01T{minutes // 60 % 24:02}:{minutes % 60:02}')


def nest(items, key):
    """Ordered {key(item): [items]}."""
    out = {}
    for item in items:
        out.setdefault(key(item), []).append(item)
    return out


def render(showings, failed, out_dir, now=None, local_posters=False):
    now = now or datetime.now(scrapers.NYC)
    for s in showings:
        for field in ('url', 'film_url', 'poster'):
            if field in s:
                s[field] = safe_url(s[field])
    films = group_films(showings)
    tmdb.enrich(films)
    out_dir.mkdir(parents=True, exist_ok=True)
    if local_posters:
        posters.localize(films, out_dir)
    by_film = [(s, f) for f in films for s in f['showings']]
    by_film.sort(key=lambda pair: (pair[0]['start'], pair[1]['title']))
    for film in films:
        film['days'] = {day: nest(items, lambda s: s['theater'])
                        for day, items in nest(film['showings'], lambda s: s['start'][:10]).items()}

    env = Environment(loader=FileSystemLoader(ROOT / 'templates'), autoescape=True)
    env.filters.update(clock=clock, day_label=day_label, clock_minutes=clock_minutes)
    env.globals.update(tags=tags, end_minutes=end_minutes)
    context = {
        'films': films,
        'timeline': nest(by_film, lambda pair: pair[0]['start'][:10]),
        'tags': [t for t in TAGS if any(t in tags(s) for s in showings)],
        'days': sorted({s['start'][:10] for s in showings}),
        'theaters': [t for t in scrapers.THEATERS if any(s['theater'] == t for s in showings)],
        'failed': failed,
        'short_names': SHORT_NAMES,
        'built': now.isoformat(timespec='seconds'),
        'built_label': f'{now:%b} {now.day}, {clock(now.replace(tzinfo=None).isoformat())}',
    }
    for page in ('index.html', 'by-time.html'):
        (out_dir / page).write_text(env.get_template(page).render(page=page, **context), encoding='utf-8')
    for asset in (ROOT / 'static').iterdir():
        shutil.copy(asset, out_dir / asset.name)
    return films


def main():
    showings = scrapers.scrape_all()
    if not showings:
        sys.exit('No showtimes from any theater: not building, the deployed site is left as it is.')
    missing, thin = scrapers.check(showings)
    films = render(showings, missing, ROOT / 'docs', local_posters=True)
    problems = [f'no showtimes from {t}' for t in missing] + [f'only a few days from {t}' for t in thin]
    print(f'Built {len(films)} films, {len(showings)} showings. Problems: {problems or "none"}')
    # Lets the workflow deploy what we have and still go red.
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
            out.write(f"problems={'; '.join(problems)}\n")


if __name__ == '__main__':
    main()
