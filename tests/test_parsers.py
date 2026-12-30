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

    def test_film_page_labels_from_three_sites(self):
        forum = scrapers.parse_film_page(
            '<p>U.S., 1932<br>Directed by RY&Ucirc;SUKE HAMAGUCHI&#8239;<br>Starring A, B, C, D<br>Approx. 83 min.</p>')
        self.assertEqual((forum['director'], forum['year'], forum['cast'], forum['runtime']),
                         ('Ry\u00fbsuke Hamaguchi', '1932', ['A', 'B', 'C'], 83))
        ifc = scrapers.parse_film_page(
            '<meta name="description" content="Thu Dec 17: Q&amp;A after the show!  A story.">'
            '<b>Year</b><p>2026</p><b>Running Time</b><p>120 minutes</p><b>Director</b><p>Lukas Dhont</p>')
        self.assertEqual((ifc['director'], ifc['year'], ifc['runtime']), ('Lukas Dhont', '2026', 120))
        self.assertEqual(len(ifc['events']), 1)
        self.assertNotIn('director', scrapers.parse_film_page('<a>Director Shirts</a>'))
        self.assertEqual(scrapers.names('HANNS ZISCHLER AND Kate O&#39;Flynn'), ['Hanns Zischler', "Kate O'Flynn"])
        nitehawk = scrapers.parse_film_page('<b>Director:</b><p>Robert Eggers</p><b>Starring:</b><p>A, B</p>')
        self.assertEqual((nitehawk['director'], nitehawk['cast']), ('Robert Eggers', ['A', 'B']))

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

    def test_event_notes_apply_only_on_their_dates(self):
        note = 'Q&A with the director on Saturday, Januarty 2nd'
        self.assertEqual(scrapers.event_tags(note, date(2027, 1, 2)), ['Q&A'])
        self.assertEqual(scrapers.event_tags(note, date(2027, 1, 3)), [])
        through = 'Pre-recorded Q&A follows all shows through Thursday, 12/31.'
        self.assertEqual(scrapers.event_tags(through, TODAY), ['Q&A'])
        self.assertEqual(scrapers.event_tags(through, date(2027, 1, 1)), [])
        self.assertEqual(scrapers.event_tags('She is introduced to a stranger', TODAY), [])

    def test_amenity_becomes_event_not_format(self):
        s = scrapers.showing('X', 'Film', TODAY, '19:00', 'u', format='35mm, Q&A to follow the screening')
        self.assertEqual((s['format'], s['event']), ('35mm', 'Q&A'))

    def test_lincoln(self):
        [s] = scrapers.parse_lincoln(json.loads(text('lincoln.json')))
        self.assertEqual((s['theater'], s['start'], s['format'], s['sold_out']),
                         ('Film at Lincoln Center - EBM', '2026-12-30T19:45', 'Open Captions', True))


if __name__ == '__main__':
    unittest.main()
