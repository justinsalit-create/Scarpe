import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import gtm_programs as g  # noqa: E402

ROW = ('<tr class="row-{i}"><td class="column-1"><a href="{url}"><img src="x.png" /></a><br /><h2><strong>'
       '<a href="{url}" target="_blank">{name}</a></strong></h2></td><td class="column-2">Stuff</td>'
       '<td class="column-3">{cat}</td></tr>')


def table(*rows):
    head = '<tr class="row-1"><th>Brand</th><th>Products</th><th>Category</th></tr>'
    return "<table>" + head + "".join(ROW.format(i=i + 2, url=u, name=n, cat=c) for i, (u, n, c) in
                                      enumerate(rows)) + "</table>"


class DetoxProjectTest(unittest.TestCase):
    def test_keeps_food_brands_with_root_site(self):
        page = table(("https://minorfigures.com/shop/oat", "Minor Figures", "Oat Milk"),
                     ("http://centralbean.com/", "Central Bean Co.", "Beans"))
        rows = g.detox_rows(page)
        self.assertEqual([r["name"] for r in rows], ["Minor Figures", "Central Bean Co."])
        self.assertEqual(rows[0]["website"], "https://minorfigures.com/")
        self.assertEqual(rows[0]["country"], "US")

    def test_skips_supplements_cbd_and_social(self):
        page = table(("https://pills.com/", "Pills Co", "Dietary Supplements"),
                     ("https://calm.com/", "Calm", "Hemp CBD"),
                     ("https://www.instagram.com/brand/", "Brand", "Honey"),
                     ("https://tzo.com/", "Tzo Natural", "Cream"))
        self.assertEqual(g.detox_rows(page), [])

    def test_country_from_domain_and_dedupe(self):
        page = table(("https://www.kiwihoney.co.nz/", "Kiwi Honey", "Honey"),
                     ("https://www.kiwihoney.co.nz/other", "Kiwi Honey Ltd", "Honey"),
                     ("https://maple.ca/", "Maple", "Syrup"))
        rows = g.detox_rows(page)
        self.assertEqual([(r["name"], r["country"]) for r in rows], [("Kiwi Honey", "NZ"), ("Maple", "CA")])

    def test_sour_cream_kept_and_nz_from_text(self):
        page = table(("https://dairy.com/", "Dairy", "Oat Milk, Sour Cream"),
                     ("https://threepeaksnz.com/", "Three Peaks Organic NZ", "Honey"))
        rows = g.detox_rows(page)
        self.assertEqual([(r["name"], r["country"]) for r in rows], [("Dairy", "US"), ("Three Peaks Organic NZ", "NZ")])

    def test_registered(self):
        self.assertIn("detox_project", g.SOURCES)


if __name__ == "__main__":
    unittest.main()
