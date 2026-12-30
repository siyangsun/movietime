"""Shrink posters at build time: theaters serve multi-megabyte originals."""
import hashlib
import io
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

import scrapers

WIDTH, HEIGHT = 440, 660  # twice the displayed size, for sharp screens


def shrink(data):
    """Image bytes -> WebP just big enough to cover WIDTH x HEIGHT."""
    image = Image.open(io.BytesIO(data)).convert('RGB')
    scale = min(1, max(WIDTH / image.width, HEIGHT / image.height))
    image = image.resize((round(image.width * scale), round(image.height * scale)))
    out = io.BytesIO()
    image.save(out, 'WEBP', quality=80)
    return out.getvalue()


def localize(films, out_dir, get=scrapers.get):
    """Point each film at a small local copy; keep the original link if that fails."""
    (out_dir / 'posters').mkdir(parents=True, exist_ok=True)

    def one(film):
        url = film.get('poster')
        if not url:
            return
        name = f'posters/{hashlib.sha1(url.encode()).hexdigest()[:16]}.webp'
        try:
            (out_dir / name).write_bytes(shrink(get(url).content))
            film['poster'] = name
        except Exception as error:
            print(f'  poster left remote {url}: {type(error).__name__}')

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, films))
