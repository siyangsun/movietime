"""Optional: fill in missing poster / director / cast / score from themoviedb.org.

Does nothing unless the TMDB_API_KEY environment variable (a v3 API key) is set.
"""
import os
import re

import requests

API = 'https://api.themoviedb.org/3'


def same(a, b):
    return re.sub(r'\W', '', a).lower() == re.sub(r'\W', '', b).lower()


def lookup(title, year, key, get):
    params = {'api_key': key, 'query': title, **({'year': year} if year else {})}
    results = get(f'{API}/search/movie', params)['results']
    # Exact title only: a wrong poster is worse than none.
    match = next((r for r in results if same(r['title'], title)), None)
    if not match:
        return {}
    movie = get(f"{API}/movie/{match['id']}", {'api_key': key, 'append_to_response': 'credits'})
    credits = movie.get('credits', {})
    found = {
        'poster': movie.get('poster_path') and f"https://image.tmdb.org/t/p/w342{movie['poster_path']}",
        'director': ', '.join(p['name'] for p in credits.get('crew', []) if p.get('job') == 'Director'),
        'cast': [p['name'] for p in credits.get('cast', [])[:3]],
        'year': (movie.get('release_date') or '')[:4],
        'runtime': movie.get('runtime'),
        'score': f"{movie['vote_average']:.1f}" if movie.get('vote_count', 0) >= 50 else '',
    }
    return {k: v for k, v in found.items() if v}


def _get(url, params):
    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    return response.json()


def enrich(films, key=None, get=_get):
    key = key or os.environ.get('TMDB_API_KEY')
    if not key:
        print('TMDB_API_KEY not set: skipping TMDB lookup')
        return
    for film in films:
        try:
            for field, value in lookup(film['title'], film.get('year'), key, get).items():
                if not film.get(field):
                    film[field] = value
        except Exception as error:
            # Never print the error itself: its URL contains the API key.
            print(f"TMDB lookup failed, stopping: {type(error).__name__}")
            return
