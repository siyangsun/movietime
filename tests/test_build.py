import io
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
import build  # noqa: E402
import posters  # noqa: E402
import scrapers  # noqa: E402
import tmdb  # noqa: E402


def show(title, theater='IFC Center', start='2026-12-30T22:00', **extra):
    return {'title': title, 'theater': theater, 'start': start, 'url': 'https://x', 'format': '', **extra}


class BuildTests(unittest.TestCase):
    def test_grouping_merges_theaters_and_orders_by_time(self):
        [film] = build.group_films([
            show('All Of A Sudden', 'Film Forum', '2026-12-30T22:00'),
            show('All of a Sudden', 'Metrograph', '2026-12-30T11:00'),
        ])
        self.assertEqual(film['title'], 'All of a Sudden')
        self.assertEqual([s['start'][-5:] for s in film['showings']], ['11:00', '22:00'])

    def test_remakes_stay_separate(self):
        self.assertEqual(len(build.group_films([show('Suspiria', year='1977'), show('Suspiria', year='2018')])), 2)

    def test_render_drops_script_urls_and_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            build.render([show('<b>X</b>', url='javascript:alert(1)')], ['Metrograph'], Path(tmp))
            for page in ('index.html', 'by-time.html'):
                html = (Path(tmp) / page).read_text()
                self.assertNotIn('javascript:', html)
                self.assertNotIn('<b>X</b>', html)
                self.assertIn('Metrograph', html)

    def test_tags_and_end_times(self):
        s = show('A', start='2026-12-30T23:00', format='35mm, DCP', event='Q&A')
        self.assertEqual(build.tags(s), ['35mm', 'Q&A'])
        self.assertEqual(build.end_minutes(s, '90'), 24 * 60 + 30)
        self.assertEqual(build.clock_minutes(24 * 60 + 30), '12:30 am')
        self.assertIsNone(build.end_minutes(s, None))

    def test_check_flags_missing_and_thin_theaters(self):
        week = [show('A', t, f'2026-12-{d}T20:00') for t in scrapers.THEATERS for d in (29, 30, 31)]
        self.assertEqual(scrapers.check(week), ([], []))
        ebm, forum = 'Film at Lincoln Center - EBM', 'Film Forum'
        broken = [s for s in week if s['theater'] != ebm
                  and not (s['theater'] == forum and s['start'] > '2026-12-30')]
        self.assertEqual(scrapers.check(broken), ([ebm], [forum]))

    def test_posters_are_shrunk_and_failures_keep_the_link(self):
        original = io.BytesIO()
        Image.new('RGB', (2000, 3000)).save(original, 'PNG')

        def fake_get(url):
            if 'bad' in url:
                raise OSError
            return type('R', (), {'content': original.getvalue()})
        films = [{'poster': 'https://x/good'}, {'poster': 'https://x/bad'}]
        with tempfile.TemporaryDirectory() as tmp:
            posters.localize(films, Path(tmp), get=fake_get)
            self.assertEqual(Image.open(Path(tmp) / films[0]['poster']).size, (440, 660))
        self.assertEqual(films[1]['poster'], 'https://x/bad')

    def test_tmdb_fills_only_missing_fields(self):
        def fake_get(url, params):
            if 'search' in url:
                return {'results': [{'id': 1, 'title': 'Carol'}]}
            return {'poster_path': '/p.jpg', 'release_date': '2015-11-20',
                    'credits': {'crew': [{'job': 'Director', 'name': 'Someone Else'}]}}
        film = {'title': 'Carol', 'director': 'Todd Haynes'}
        tmdb.enrich([film], key='k', get=fake_get)
        self.assertEqual((film['director'], film['year']), ('Todd Haynes', '2015'))
        self.assertTrue(film['poster'].endswith('/p.jpg'))


if __name__ == '__main__':
    unittest.main()
