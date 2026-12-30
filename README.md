# movietime

Showtimes for NYC independent cinemas: https://siyangsun.github.io/movietime/

## How it works

A daily GitHub Action runs `src/build.py`, which:

1. scrapes each theater's own site (`src/scrapers.py`), 14 days ahead
2. optionally fills missing posters and credits from TMDB (`src/tmdb.py`)
3. shrinks posters (`src/posters.py`), then renders `templates/` + `static/` into `docs/`, which is deployed to the `gh-pages` branch

Failed requests are retried. If a theater returns nothing, or only a day or two, what was found
still deploys and the run fails so you hear about it.
If all of them return nothing, nothing is deployed.

| Theater | Source |
|---|---|
| Angelika, Village East | Reading Cinemas JSON API |
| Film at Lincoln Center | `api.filmlinc.org/showtimes` |
| Film Forum, IFC Center, Metrograph, Nitehawk | page HTML |

Set the `TMDB_API_KEY` repository secret (a free v3 key from themoviedb.org) to enable TMDB.

## Develop

```sh
pip install -r requirements.txt
python -m unittest discover -s tests
python src/build.py
python -m http.server 8000 -d docs
```

Adding a theater: write a parser that returns `showing(...)` records, add it to `SOURCES`,
and add a small saved page under `tests/fixtures/`.

This product uses the TMDB API but is not endorsed or certified by TMDB.

## todo

- spoiler-free descriptions
- theater locations/maps
