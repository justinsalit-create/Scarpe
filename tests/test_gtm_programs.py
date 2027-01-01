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


def clp_page(name, site, body):
    return ('<html><head><script>var x="Join our community capsule";</script></head><body>'
            '<h1 class="elementor-heading-title elementor-size-default">Brand: ' + name + '</h1>'
            '<a class="elementor-icon elementor-social-icon elementor-social-icon-facebook-f" '
            'href="https://www.facebook.com/x/">f</a>'
            '<a class="elementor-icon elementor-social-icon elementor-social-icon-link elementor-repeater-item-1" '
            'href="' + site + '" target="_blank">Link</a><p>' + body + '</p>'
            '<p>Join our community of informed consumers.</p><footer>Protein powder study</footer>'
            '<a class="elementor-social-icon elementor-social-icon-linkedin-in" '
            'href="https://www.linkedin.com/company/clp/">in</a></body></html>')


class CleanLabelTest(unittest.TestCase):
    def test_food_brand_kept_with_root_site(self):
        e = g.clp_entry(clp_page("Base Culture", "https://BaseCulture.com/shop/bread", "Sourdough bread"), "u")
        self.assertEqual((e["name"], e["website"], e["country"]), ("Base Culture", "https://baseculture.com/", "US"))

    def test_footer_and_script_text_ignored(self):
        self.assertIsNotNone(g.clp_entry(clp_page("Oats", "https://oats.co.uk/", "Rolled oats"), "u"))
        self.assertEqual(g.clp_entry(clp_page("Oats", "https://oats.co.uk/", "Rolled oats"), "u")["country"], "UK")

    def test_supplements_pet_and_personal_care_skipped(self):
        for body in ("Vitamin D capsules", "Grass-fed whey protein", "Dog food and treats", "Mineral sunscreen"):
            self.assertIsNone(g.clp_entry(clp_page("X", "https://x.com/", body), "u"), body)

    def test_no_brand_site(self):
        self.assertIsNone(g.clp_entry(clp_page("X", "https://www.instagram.com/x/", "Bread"), "u"))
        self.assertIsNone(g.clp_entry("<h1>About</h1>", "u"))

    def test_not_food_domains_and_country_override(self):
        self.assertIsNone(g.clp_entry(clp_page("Smalls", "https://www.smalls.com/", "Fresh food"), "u"))
        self.assertEqual(g.clp_entry(clp_page("Angel", "https://en.angelyeast.com/", "Yeast"), "u")["country"], "CN")

    def test_registered_more27(self):
        self.assertIn("clean_label", g.SOURCES)


def ci_page(name, site, cats, town="Donnellson"):
    items = "".join(f'<div class="field__item">{c}</div>' for c in cats)
    link = (f'<div class="field field--name-field-link field--type-link field--label-hidden field__item">'
            f'<a href="{site}" class="btn btn-success">Visit Website</a></div>') if site else ""
    return (f'<h1><span class="field field--name-title field--type-string field--label-hidden">{name}</span></h1>'
            f'<p class="address"><span class="locality">{town}</span>, IA</p>{link}'
            f'<div class="field field--name-field-profile-categories field--type-entity-reference '
            f'field--label-above"><div class="field__label">Business Classification</div>'
            f'<div class="field__items">{items}</div>\n</div>\n</div>')


class ChooseIowaTest(unittest.TestCase):
    def test_keeps_food_makers(self):
        e = g.choose_iowa_entry(ci_page("Harvestville Farm", "https://www.HarvestvilleFarm.com/shop",
                                        ["Agritourism", "Farms/Growers", "Farm Store"]), "u")
        self.assertEqual(e["website"], "https://www.harvestvillefarm.com/")
        self.assertEqual((e["name"], e["city"], e["country"]), ("Harvestville Farm", "Donnellson", "US"))
        self.assertIsNotNone(g.choose_iowa_entry(ci_page("Brew", "https://brew.com", ["Breweries"]), "u"))

    def test_skips_non_makers_and_missing_sites(self):
        for cats in (["Restaurants"], ["Farmers Markets"], ["Flowers", "Greenhouse/Nursery"], ["Retail"], []):
            self.assertIsNone(g.choose_iowa_entry(ci_page("X", "https://x.com/", cats), "u"), cats)
        self.assertIsNone(g.choose_iowa_entry(ci_page("X", "", ["Wineries"]), "u"))
        self.assertIsNone(g.choose_iowa_entry(ci_page("X", "https://www.facebook.com/x", ["Wineries"]), "u"))

    def test_registered_more28(self):
        self.assertIn("choose_iowa", g.SOURCES)


class KnownExtraFieldsTest(unittest.TestCase):
    def test_row_with_extra_fields_does_not_crash(self):
        import tempfile
        from unittest import mock
        gh = g.gh
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "results", "x"))
            with open(os.path.join(d, "results", "x", "a.csv"), "w") as f:
                f.write("name,email,website\nA,a@a.com,https://a.com/,extra,more\n")
            with mock.patch.object(gh, "HANDOFF", d), mock.patch.object(gh.ub, "known", lambda: (set(), set())):
                em, dom = gh.known()
        self.assertIn("a@a.com", em)
        self.assertIn("a.com", dom)


if __name__ == "__main__":
    unittest.main()
