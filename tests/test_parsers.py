import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))
import scrapers  # noqa: E402

FIXTURES = Path(__file__).parent / 'fixtures'
TODAY = date(2026, 12, 30)


def text(name):
    return (FIXTURES / name).read_text(encoding='utf-8')


class ParserTests(unittest.TestCase):
    def test_film_forum(self):
        out = scrapers.parse_film_forum(text('film_forum.html'), TODAY)
        self.assertEqual([s['start'] for s in out],
                         ['2026-12-30T11:00', '2026-12-30T15:10', '2027-01-01T12:15'])
        self.assertEqual(out[1]['format'], 'DCP')
        self.assertEqual(out[2]['title'], "The Friend's House Is Here")

    def test_film_forum_director_is_decoded(self):
        film = scrapers.parse_film_forum_film('<p>Directed by RY&Ucirc;SUKE HAMAGUCHI&#8239;</p>')
        self.assertEqual(film['director'], 'Ry\u00fbsuke Hamaguchi')

    def test_ifc(self):
        [s] = scrapers.parse_ifc(text('ifc.html'), TODAY)
        self.assertEqual((s['title'], s['format'], s['start'], s['url']),
                         ('Coward', 'Open Captions', '2027-01-01T10:35', 'https://tickets.ifccenter.com/1'))

    def test_metrograph(self):
        first, second = scrapers.parse_metrograph(text('metrograph.html'), TODAY)
        self.assertEqual((first['title'], first['director'], first['year'], first['runtime']),
                         ('Carol', 'Todd Haynes', '2015', 118))
        self.assertTrue(second['sold_out'])

    def test_nitehawk(self):
        html = text('nitehawk.html')
        self.assertEqual(list(scrapers.nitehawk_day_urls(html)), ['2026-12-30'])
        first, second = scrapers.parse_nitehawk(html, TODAY)
        self.assertEqual(first['start'], '2026-12-30T14:15')
        self.assertEqual(second['url'], 'https://nitehawkcinema.com/prospectpark/purchase/1/')
        self.assertTrue(second['sold_out'])

    def test_angelika(self):
        [s] = scrapers.parse_angelika(json.loads(text('angelika.json')), '0000000005')
        self.assertEqual((s['title'], s['format'], s['start']), ('Artificial', '35mm', '2026-12-30T18:45'))
        self.assertEqual(len(s['cast']), 3)

    def test_lincoln(self):
        [s] = scrapers.parse_lincoln(json.loads(text('lincoln.json')))
        self.assertEqual((s['theater'], s['start'], s['format'], s['sold_out']),
                         ('Film at Lincoln Center - EBM', '2026-12-30T19:45', 'Open Captions', True))


if __name__ == '__main__':
    unittest.main()
