import os
import sys
import unittest
import urllib.error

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


def paso_page(name, site, town="Paso Robles"):
    link = (f'<h4>Website</h4><p><a itemprop="url" content="{site}" href="{site}">{site}</a></p>') if site else ""
    return (f'<h1 class="age-gate__heading-title">Paso Robles Wine Country Alliance</h1>'
            f'<h1 style="font-size: 1.6em;" itemprop="name" content="{name}" class="member-name">{name}</h1>'
            f'{link}<h4>Email</h4><p><a itemprop="email" content="info@x.com" href="mailto:info@x.com">x</a></p>'
            f'<meta itemprop="addressLocality" content="{town}">')


def _j_ended(path):
    import json as _j
    return _j.load(open(path))["ended"]


class PasoWineTest(unittest.TestCase):
    def test_entry(self):
        e = g.paso_entry(paso_page("Smith &amp; Hook", "https://www.SmithAndHook.com/visit"), "u")
        self.assertEqual(e["website"], "https://www.smithandhook.com/")
        self.assertEqual((e["name"], e["city"], e["country"]), ("Smith & Hook", "Paso Robles", "US"))

    def test_skips_missing_or_social_sites(self):
        self.assertIsNone(g.paso_entry(paso_page("Test1234", ""), "u"))
        self.assertIsNone(g.paso_entry(paso_page("X", "https://www.facebook.com/x"), "u"))
        self.assertIsNone(g.paso_entry(paso_page("X", "https://pasowine.com/"), "u"))

    def test_member_links(self):
        page = ('<a href="https://pasowine.com/member/aaron-wines/">A</a>'
                '<a href="https://pasowine.com/member/aaron-wines/">A</a>'
                '<a href="https://pasowine.com/member_type/winery/page/2/">next</a>')
        self.assertEqual(g.paso_members(page), ["https://pasowine.com/member/aaron-wines/"])

    def test_crawl_resumes_from_progress(self):
        import tempfile
        from unittest import mock
        pages = {"https://pasowine.com/member_type/winery/": '<a href="https://pasowine.com/member/a-wines/">',
                 "https://pasowine.com/member/a-wines/": paso_page("A Wines", "https://awines.com/"),
                 "https://pasowine.com/member/b-wines/": paso_page("B Wines", "https://bwines.com/")}
        calls = []

        def fake(u, delay=1.0):
            calls.append(u)
            if "/page/" in u:
                raise urllib.error.HTTPError(u, 404, "Not Found", {}, None)
            return pages.get(u, "<html></html>")
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "p.json")
            with mock.patch.object(g, "fetch", fake):
                self.assertEqual([e["name"] for e in g.paso_wine(prog)], ["A Wines"])
                n = len(calls)
                self.assertEqual(_j_ended(prog), ["winery", "emerging_wineries"])
                import json as _j
                st = _j.load(open(prog))
                st["urls"].append("https://pasowine.com/member/b-wines/")
                _j.dump(st, open(prog, "w"))
                names = [e["name"] for e in g.paso_wine(prog)]
        self.assertEqual(names, ["A Wines", "B Wines"])
        self.assertEqual(calls[n:], ["https://pasowine.com/member/b-wines/"])  # nothing fetched twice

    def test_registered_more29(self):
        self.assertIn("paso_wine", g.SOURCES)


def napa_card(i, name, site, addr="588 Zinfandel Lane, Saint Helena", kind="winery"):
    link = (f'<a href="{site}" title="{name} Website" class="map-list-card-link">Website</a>') if site else ""
    return (f'<div id="location-{i}" data-id="{i}" class="map-list-item" '
            f'data-filters="[&quot;Napa&quot;,&quot;{kind}&quot;]"><h3 class="map-list-card-title x">'
            f'<a href="https://napavalley.wine/winemakers/wineries/{i}">{name}</a></h3>'
            f'<div class="map-list-card-address body-small">{addr}</div>'
            f'<a href="/winemakers/wineries/{i}" title="View {name} Profile">Profile</a>{link}</div>')


class NapaWineTest(unittest.TestCase):
    def test_cards(self):
        page = ("<html>" + napa_card(1, "Smith &amp; Sons", "https://www.SmithSons.com/?utm_source=Napa+Valley+Wines")
                + napa_card(2, "Dup", "https://smithsons.com/x")
                + napa_card(3, "No Site", "") + napa_card(4, "Social", "https://www.instagram.com/x")
                + napa_card(5, "Tasting Room", "https://room.com/", kind="restaurant")
                + napa_card(6, "Far", "https://far.com/", addr="Address Not Available") + "</html>")
        e = g.napa_cards(page)
        self.assertEqual([x["name"] for x in e], ["Smith & Sons", "Far"])
        self.assertEqual((e[0]["website"], e[0]["city"], e[0]["country"]),
                         ("https://www.smithsons.com/", "Saint Helena", "US"))
        self.assertEqual(e[1]["city"], "")

    def test_registered_more30(self):
        self.assertIn("napa_wine", g.SOURCES)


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



def temecula_page(name, site, town="Temecula"):
    link = f'<p><a href="{site}" target="_blank" class="fancy_button">Website</a></p>' if site else ""
    return (f'<title>{name} | Temecula Valley Winegrowers Association</title><h1>\n\t<em class="border">Discover'
            f'</em>\n\t<span>{name}</span>\n</h1><p>Intro</p>{link}'
            f"html: '<div class=\"google_map_info_window\"><strong>{name}</strong><br/>1 Calle Contento<br/>"
            f"{town},  92591',")


class TemeculaWineTest(unittest.TestCase):
    def test_entry(self):
        e = g.temecula_entry(temecula_page("Smith &amp; Hook", "http://www.SmithAndHook.com/visit"), "u")
        self.assertEqual(e["website"], "http://www.smithandhook.com/")
        self.assertEqual((e["name"], e["city"], e["country"], e["src"]), ("Smith & Hook", "Temecula", "US", "u"))
        self.assertEqual(g.temecula_entry(temecula_page("A", "https://a.com", town="Aguanga"), "u")["city"],
                         "Aguanga")

    def test_skips_missing_or_social_sites(self):
        self.assertIsNone(g.temecula_entry(temecula_page("X", ""), "u"))
        self.assertIsNone(g.temecula_entry(temecula_page("X", "https://www.facebook.com/x"), "u"))
        self.assertIsNone(g.temecula_entry(temecula_page("X", "https://www.temeculawines.org/"), "u"))

    def test_member_links(self):
        page = ('<a href="/winery/falkner-winery/">F</a><a href="/winery/falkner-winery/">F</a>'
                '<a href="/wineries/lodging/">L</a><a href="/winery-map/">M</a>')
        self.assertEqual(g.temecula_members(page), ["https://www.temeculawines.org/winery/falkner-winery/"])

    def test_crawl_resumes_and_honors_delay(self):
        import json as _j
        import tempfile
        from unittest import mock
        T = g.TEMECULA
        pages = {T + "/wineries/": '<a href="/winery/a-wines/">A</a><a href="/winery/b-wines/">B</a>',
                 T + "/winery/a-wines/": temecula_page("A Wines", "https://awines.com/"),
                 T + "/winery/b-wines/": temecula_page("B Wines", "https://bwines.com/")}
        calls, fail = [], {T + "/winery/b-wines/"}

        def fake(u, delay=1.0):
            calls.append((u, delay))
            if u in fail:
                raise OSError("connection reset")
            return pages[u]
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "p.json")
            with mock.patch.object(g, "fetch", fake):
                self.assertEqual([e["name"] for e in g.temecula_wine(prog)], ["A Wines"])
                self.assertEqual(len(_j.load(open(prog))["urls"]), 2)
                n = len(calls)
                fail.clear()
                names = [e["name"] for e in g.temecula_wine(prog)]
        self.assertEqual(names, ["A Wines", "B Wines"])
        self.assertEqual(calls[n:], [(T + "/winery/b-wines/", 10)])  # only the failed page is fetched again
        self.assertTrue(all(dl == 10 for _, dl in calls))  # robots.txt Crawl-delay 10

    def test_registered_more31(self):
        self.assertIn("temecula_wine", g.SOURCES)


def wi_cheese_page(name, site, town="Oak Creek"):
    return (f'<h1>{name}</h1><div class="company-info-module"><div class="company-info-section">'
            f'<div class="information">\n<div><strong>{name}</strong></div>\n<div>8625 S. Market Place</div>\n'
            f'<div>{town}, WI 53154     </div>\n<div>262-721-4412</div>\n'
            f'<div><a href="{site}" target="_blank"><span class="underline-black">Visit Website</span></a></div>\n'
            '  </div>\n</div>')


class WiCheeseTest(unittest.TestCase):
    def test_entry(self):
        e = g.wi_cheese_entry(wi_cheese_page("Alpinage Cheese LLC", "https://www.AlpinageCheese.com/shop?x=1"), "u")
        self.assertEqual(e, {"name": "Alpinage Cheese LLC", "website": "https://www.alpinagecheese.com/",
                             "city": "Oak Creek", "country": "US", "src": "u"})
        self.assertEqual(g.wi_cheese_entry(wi_cheese_page("A", "https://a.com", town="Fond du Lac"), "u")["city"],
                         "Fond du Lac")

    def test_entry_fallback_button(self):
        page = '<h1>B Cheese</h1><a href="https://bcheese.com/" class="button">SEE ALL CHEESES ON B\'S WEBSITE</a>'
        self.assertEqual(g.wi_cheese_entry(page, "u")["website"], "https://bcheese.com/")

    def test_entry_rejects(self):
        self.assertIsNone(g.wi_cheese_entry(wi_cheese_page("X", ""), "u"))
        self.assertIsNone(g.wi_cheese_entry(wi_cheese_page("X", "https://www.facebook.com/x"), "u"))
        self.assertIsNone(g.wi_cheese_entry(wi_cheese_page("X", "https://www.wisconsincheese.com/"), "u"))

    def test_member_links(self):
        page = ('<a href="/wi-cheese-companies/1310/alpinage-cheese">A</a>'
                '<a href="/wi-cheese-companies/1310/alpinage-cheese">A</a><a href="/our-cheese/our-makers">M</a>')
        self.assertEqual(g.wi_cheese_members(page),
                         ["https://www.wisconsincheese.com/wi-cheese-companies/1310/alpinage-cheese"])

    def test_crawl_resumes(self):
        import json as _j
        import tempfile
        from unittest import mock
        W = g.WI_CHEESE
        a, b = W + "/wi-cheese-companies/1/a", W + "/wi-cheese-companies/2/b"
        pages = {W + "/our-cheese/our-makers": '<a href="/wi-cheese-companies/1/a">A</a>'
                                               '<a href="/wi-cheese-companies/2/b">B</a>',
                 a: wi_cheese_page("A Cheese", "https://acheese.com/"),
                 b: wi_cheese_page("B Cheese", "https://bcheese.com/")}
        calls, fail = [], {b}

        def fake(u, delay=1.0):
            calls.append(u)
            if u in fail:
                raise OSError("connection reset")
            return pages[u]
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "p.json")
            with mock.patch.object(g, "fetch", fake):
                self.assertEqual([e["name"] for e in g.wi_cheese(prog)], ["A Cheese"])
                self.assertEqual(len(_j.load(open(prog))["urls"]), 2)
                n = len(calls)
                fail.clear()
                names = [e["name"] for e in g.wi_cheese(prog)]
        self.assertEqual(names, ["A Cheese", "B Cheese"])
        self.assertEqual(calls[n:], [b])  # only the failed page is fetched again

    def test_registered_more32(self):
        self.assertIn("wi_cheese", g.SOURCES)


def or_cheese_page(name, site, town="Bandon"):
    return (f'<h1 class="entry-title">{name}</h1><h1 class="cheesetrail_title">{name}</h1>'
            f"<p><i class=\"fa fa-globe\"></i> <a href='{site}' target='_blank'>Visit website</a></p>"
            f'<p>680 2nd St SE\n{town}, OR 97411<br></p>'
            "<a href='https://www.zupans.com/' target='_blank'><img></a>")


def pa_cheese_page(name, site, town="Honesdale"):
    return (f'<h1>{name}</h1><div class="location">{town}, Pennsylvania</div><dl><dt>\n<h3>Website</h3>\n</dt>\n'
            f'<dd><a href="{site}">{site}</a></dd>\n<dt>\n<h3>Address</h3>\n</dt>\n'
            f'<dd>288 Calkins Road, {town}, PA 18431, USA</dd></dl>'
            '<p>A project of <a href="https://www.tfec.org/">TFEC</a></p>')


class StateCheeseTest(unittest.TestCase):
    OR = "https://oregoncheeseguild.org/cheesetrail/face-rock-creamery/"
    PA = "https://pacheeseguild.org/cheesemaker/calkins-creamery/"

    def test_oregon_entry(self):
        e = g.state_cheese_entry(or_cheese_page("Face Rock Creamery", "https://FaceRockCreamery.com/shop"), self.OR)
        self.assertEqual(e, {"name": "Face Rock Creamery", "website": "https://facerockcreamery.com/",
                             "city": "Bandon", "country": "US", "src": self.OR})

    def test_oregon_json_ld_fallback(self):
        page = ('<h1 class="cheesetrail_title">Y Cheese</h1><script>{"@type": "FoodEstablishment", '
                '"url": "https://ycheese.com/", "addressLocality": "Portland"}</script>')
        e = g.state_cheese_entry(page, self.OR)
        self.assertEqual((e["website"], e["city"]), ("https://ycheese.com/", "Portland"))

    def test_pennsylvania_entry(self):
        e = g.state_cheese_entry(pa_cheese_page("Calkins Creamery", "http://www.calkinscreamery.com/"), self.PA)
        self.assertEqual(e, {"name": "Calkins Creamery", "website": "http://www.calkinscreamery.com/",
                             "city": "Honesdale", "country": "US", "src": self.PA})

    def test_entry_rejects(self):
        self.assertIsNone(g.state_cheese_entry(pa_cheese_page("X", "https://www.facebook.com/x/"), self.PA))
        self.assertIsNone(g.state_cheese_entry("<h1>X</h1><p>no site</p>", self.PA))
        self.assertIsNone(g.state_cheese_entry(or_cheese_page("X", "https://oregoncheeseguild.org/"), self.OR))
        # sponsor links in the footer are not the maker's site
        self.assertIsNone(g.state_cheese_entry('<h1 class="cheesetrail_title">X</h1>'
                                               "<a href='https://www.zupans.com/'>Z</a>", self.OR))

    def test_member_links(self):
        page = ('<a href="https://oregoncheeseguild.org/cheesetrail/face-rock-creamery/">A</a>'
                '<a href="https://oregoncheeseguild.org/cheesetrail/face-rock-creamery/">A</a>'
                '<a href="https://oregoncheeseguild.org/regions/oregon-coast/">R</a>'
                '<a href="https://pacheeseguild.org/cheesemaker/calkins-creamery/">P</a>')
        self.assertEqual(g.state_cheese_members(page, g.OR_CHEESE), [self.OR])
        self.assertEqual(g.state_cheese_members(page, g.PA_CHEESE), [self.PA])

    def test_crawl_resumes(self):
        import json as _j
        import tempfile
        from unittest import mock
        a, b = self.OR, self.PA
        pages = {g.OR_CHEESE + "/cheesemakers/": f'<a href="{a}">A</a>',
                 g.PA_CHEESE + "/cheesemakers-directory/": f'<a href="{b}">B</a>',
                 a: or_cheese_page("A Cheese", "https://acheese.com/"),
                 b: pa_cheese_page("B Cheese", "https://bcheese.com/")}
        calls, fail = [], {b, g.PA_CHEESE + "/cheesemakers-directory/"}

        def fake(u, delay=1.0):
            calls.append(u)
            if u in fail:
                raise OSError("connection reset")
            return pages[u]
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "p.json")
            with mock.patch.object(g, "fetch", fake):
                self.assertEqual([e["name"] for e in g.state_cheese(prog)], ["A Cheese"])
                self.assertEqual(_j.load(open(prog))["listed"], [g.OR_CHEESE])
                n = len(calls)
                fail.clear()
                names = sorted(e["name"] for e in g.state_cheese(prog))
        self.assertEqual(names, ["A Cheese", "B Cheese"])
        self.assertEqual(calls[n:], [g.PA_CHEESE + "/cheesemakers-directory/", b])  # only what failed

    def test_registered_more33(self):
        self.assertIn("state_cheese", g.SOURCES)


def sca_page(members):
    import json as _j
    return ('<div class="card">x</div><script type="application/json" id="members_json">'
            + _j.dumps(members) + '</script>')


def sca_member(title, site, kinds=("Cheesemaker",), addr="Hereford Road, Hay-on-Wye, Herefordshire, HR3 5EW, "
               "United Kingdom of Great Britain and Northern Ireland, GB"):
    return {"title": title, "website": site, "membership_type": list(kinds), "postal_address": addr,
            "email_address": "someone@gmail.com"}


def ct_cheese_page(name, site, town="GROTON"):
    return (f'<h1 class="entry-title">{name}</h1></header><ul><li>{name}</li><li>225 LEONARD DR.<br>{town}, CT 06340'
            '</li><li>Instagram:&nbsp;<a href="https://instagram.com/x">@x</a></li>'
            f'<li><a href="{site}" target="_blank">{site}</a></li></ul><a href="https://uconn.edu/">UConn</a>')


class CheeseMakersTest(unittest.TestCase):
    def test_sca_rows(self):
        page = sca_page([sca_member("100% Hay", "https://www.100percenthay.com/shop"),
                         sca_member("Shop Only", "https://shop.co.uk", kinds=("Retailer",)),
                         sca_member("No Site", None),
                         sca_member("Irish One", "www.irishone.ie", kinds=("Cheesemaker (Irish Member)",),
                                    addr="Farm, Cork, IE"),
                         sca_member("Social", "https://www.facebook.com/x")])
        rows = g.sca_rows(page, "s")
        self.assertEqual(rows[0], {"name": "100% Hay", "website": "https://www.100percenthay.com/",
                                   "city": "Hay-on-Wye", "country": "UK", "src": "s"})
        self.assertEqual([(r["name"], r["website"], r["country"]) for r in rows[1:]],
                         [("Irish One", "http://www.irishone.ie/", "IE")])
        self.assertFalse(any("gmail" in str(r) for r in rows))  # the directory email is never used

    def test_sca_rows_bad_page(self):
        self.assertEqual(g.sca_rows("<html>no json</html>"), [])
        self.assertEqual(g.sca_rows('<script type="application/json" id="members_json">{bad</script>'), [])

    def test_ct_entry(self):
        e = g.ct_cheese_entry(ct_cheese_page("The Mystic Cheese Company", "https://www.MysticCheese.co/about"), "u")
        self.assertEqual(e, {"name": "The Mystic Cheese Company", "website": "https://www.mysticcheese.co/",
                             "city": "Groton", "country": "US", "src": "u"})
        self.assertIsNone(g.ct_cheese_entry(ct_cheese_page("X", "https://www.facebook.com/x"), "u"))

    def test_ct_members(self):
        base = g.CT_CHEESE + "/cheese-makers-directory/"
        page = f'<a href="{base}cato-corner/">C</a><a href="{base}cato-corner/">C</a><a href="{base}">D</a>'
        self.assertEqual(g.ct_cheese_members(page), [base + "cato-corner/"])

    def test_crawl_resumes(self):
        import json as _j
        import tempfile
        from unittest import mock
        base = g.CT_CHEESE + "/cheese-makers-directory/"
        a, b = base + "a/", base + "b/"
        pages = {g.SCA_CHEESE: sca_page([sca_member("UK Cheese", "https://ukcheese.co.uk/"),
                                         sca_member("Dup", "https://www.acheese.com/")]),
                 base: f'<a href="{a}">A</a><a href="{b}">B</a>',
                 a: ct_cheese_page("A Cheese", "https://acheese.com/"),
                 b: ct_cheese_page("B Cheese", "https://bcheese.com/")}
        calls, fail = [], {b, g.SCA_CHEESE}

        def fake(u, delay=1.0):
            calls.append((u, delay))
            if u in fail:
                raise OSError("connection reset")
            return pages[u]
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "p.json")
            with mock.patch.object(g, "fetch", fake):
                self.assertEqual([e["name"] for e in g.cheese_makers(prog)], ["A Cheese"])
                self.assertIsNone(_j.load(open(prog))["sca"])
                n = len(calls)
                fail.clear()
                names = sorted(e["name"] for e in g.cheese_makers(prog))
        self.assertEqual(names, ["B Cheese", "Dup", "UK Cheese"])  # acheese.com kept once (SCA row first)
        self.assertEqual([u for u, _ in calls[n:]], [g.SCA_CHEESE, b])  # only what failed
        self.assertTrue(all(dl == 2 for _, dl in calls))

    def test_registered_more34(self):
        self.assertIn("cheese_makers", g.SOURCES)

    def test_ct_entry_safelink(self):
        wrapped = ("https://nam10.safelinks.protection.outlook.com/?url=https%3A%2F%2Fwww.arethusafarm.com%2F"
                   "&amp;data=05%7C02&amp;reserved=0")
        junk = "https://newenglandwithlove.com/best/https://www.nytimes.com/x.html"
        page = f'<h1 class="entry-title">x</h1><a href="{junk}">j</a>' + ct_cheese_page("Arethusa Farm Dairy", wrapped)
        e = g.ct_cheese_entry(page, "u")
        self.assertEqual(e["website"], "https://www.arethusafarm.com/")
        self.assertEqual(g.unwrap_safelink("https://a.com/"), "https://a.com/")
        self.assertEqual(g.unwrap_safelink("https://x.safelinks.protection.outlook.com/?data=1"), "")
        self.assertIsNone(g.ct_cheese_entry(ct_cheese_page("J", junk), "u"))


def ny_dist_page(name, site, addr="12 Main St, Hudson, NY 12534"):
    return (f'<div class="place__content"><h1>{name}</h1><p>About.</p><div class="place__socials">'
            f'<a href="https://www.facebook.com/x">f</a></div></div>'
            f'<div class="place__contact"><a href="https://maps.google.com/?q={addr}" target="_blank">m</a>'
            f'<a href="{site}" target="_blank">w</a></div><a href="https://other.example.com/">o</a>')


class NyDistillersTest(unittest.TestCase):
    def test_entry(self):
        e = g.ny_dist_entry(ny_dist_page("Hudson &#038; Co", "https://www.HudsonSpirits.com/about"), "u")
        self.assertEqual(e, {"name": "Hudson & Co", "website": "https://www.hudsonspirits.com/", "city": "Hudson",
                             "country": "US", "src": "u"})
        e = g.ny_dist_entry(ny_dist_page("W", "https://w.com/", "2849 NYS Route 9N Crown Point, NY 12928"), "u")
        self.assertEqual(e["city"], "")  # no comma between street and town: left blank, never guessed
        self.assertIsNone(g.ny_dist_entry(ny_dist_page("X", "https://www.instagram.com/x"), "u"))
        self.assertIsNone(g.ny_dist_entry("<h1>X</h1>", "u"))

    def test_members(self):
        base = g.NY_DIST + "/distilleries/"
        sm = f"<url><loc>{base}b-co/</loc></url><url><loc>{base}a-co/</loc></url><url><loc>{base}a-co/</loc></url>" \
             f"<url><loc>{g.NY_DIST}/page-trails/</loc></url>"
        self.assertEqual(g.ny_dist_members(sm), [base + "a-co/", base + "b-co/"])

    def test_crawl_resumes(self):
        import tempfile
        from unittest import mock
        base = g.NY_DIST + "/distilleries/"
        a, b, c = base + "a/", base + "b/", base + "c/"
        sm = g.NY_DIST + "/distilleries-sitemap.xml"
        pages = {sm: "".join(f"<loc>{u}</loc>" for u in (a, b, c)),
                 a: ny_dist_page("A", "https://a-spirits.com/"), b: ny_dist_page("B", "https://b-spirits.com/"),
                 c: ny_dist_page("C", "https://www.a-spirits.com/x")}
        calls, fail = [], {sm}

        def fake(u, delay=1.0):
            calls.append((u, delay))
            if u in fail:
                raise OSError("connection reset")
            return pages[u]
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "p.json")
            with mock.patch.object(g, "fetch", fake):
                self.assertEqual(g.ny_distillers(prog), [])  # a failed sitemap is not saved
                fail.clear()
                fail.add(b)
                self.assertEqual([e["name"] for e in g.ny_distillers(prog)], ["A"])  # c is the same domain as a
                n = len(calls)
                fail.clear()
                names = sorted(e["name"] for e in g.ny_distillers(prog))
        self.assertEqual(names, ["A", "B"])
        self.assertEqual([u for u, _ in calls[n:]], [b])
        self.assertTrue(all(dl == 2 for _, dl in calls))

    def test_registered_more35(self):
        self.assertIn("ny_distillers", g.SOURCES)


DISCUS_PAGE = ('<div class="company-logo"> <a href="https://www.10thWhiskey.com/about" target="_blank"><img src="x"></a>'
               ' </div><div class="company-logo"><a href="http://1879-distilling.com"><img></a></div>'
               '<div class="company-logo"><a href="https://www.instagram.com/x"><img></a></div>'
               '<div class="company-logo"><a href="https://distilledspirits.org/x/"><img></a></div>'
               '<div class="company-logo"><a href="https://10thwhiskey.com/shop"><img></a></div>'
               '<a href="https://notamember.com/">footer</a>')


class DiscusCraftTest(unittest.TestCase):
    def test_members(self):
        r = g.discus_members(DISCUS_PAGE, "src")
        self.assertEqual([(e["name"], e["website"]) for e in r],
                         [("10Thwhiskey", "https://www.10thwhiskey.com/"), ("1879 Distilling", "http://1879-distilling.com/")])
        self.assertTrue(all(e["country"] == "US" and e["src"] == "src" and e["city"] == "" for e in r))

    def test_loader_fetches_once_politely(self):
        from unittest import mock
        calls = []

        def fake(u, delay=1.0):
            calls.append((u, delay))
            return DISCUS_PAGE
        with mock.patch.object(g, "fetch", fake):
            self.assertEqual(len(g.SOURCES["discus_craft"][0]()), 2)
        self.assertEqual(calls, [(g.DISCUS_CRAFT, 2)])
        self.assertEqual(g.SOURCES["discus_craft"][1], "US")
        self.assertNotIn("mo_distillers", g.SOURCES)


MI_PAGE = ('<div id="LocationsArray" class="d-none">[{&#39;Name&#39;: \t\t\t&#39;127 Brewing&#39;,&#39;Address&#39;: '
           '&#39;3090 Shirley Dr.&#39;,&#39;City&#39;: \t&#39;Jackson&#39;,&#39;State&#39;: &#39;MI&#39;,'
           '&#39;WebsiteLink&#39;: \t&#39;www.facebook.com127brewing&#39;,&#39;IncludeOnMap&#39;: &#39;True&#39;,'
           '&#39;LatLng&#39;: {&#39;lat&#39;: 42.2}},'
           '{&#39;Name&#39;: \t&#39;Aberrant Ales&#39;,&#39;Address&#39;: &#39;219 W Grand River&#39;,&#39;City&#39;: '
           '&#39;Howell&#39;,&#39;State&#39;: &#39;MI&#39;,&#39;WebsiteLink&#39;: &#39;www.aberrantales.comhome&#39;,'
           '&#39;PhoneNumber&#39;: &#39;&#39;,&#39;LatLng&#39;: {&#39;lat&#39;: 42.6}},'
           '{&#39;Name&#39;: &#39;Arbor Brewing Co. &#39;,&#39;City&#39;: &#39;Ypsilanti&#39;,'
           '&#39;WebsiteLink&#39;: &#39;www.arborbrewing.combrewery/&#39;,&#39;LatLng&#39;: {&#39;lat&#39;: 42.2}},'
           '{&#39;Name&#39;: &#39;Arbor Brewing Pub&#39;,&#39;City&#39;: &#39;Ann Arbor&#39;,'
           '&#39;WebsiteLink&#39;: &#39;https://arborbrewing.com/pub&#39;,&#39;LatLng&#39;: {&#39;lat&#39;: 42.3}},'
           '{&#39;Name&#39;: &#39;707 Brewery&#39;,&#39;City&#39;: &#39;Caledonia&#39;,'
           '&#39;WebsiteLink&#39;: &#39;&#39;,&#39;LatLng&#39;: {&#39;lat&#39;: 42.8}}]</div>')


class MiBeerTest(unittest.TestCase):
    def test_site_repair(self):
        self.assertEqual(g.mi_site("www.aberrantales.comhome"), "https://www.aberrantales.com/")
        self.assertEqual(g.mi_site("https://archivalbrewing.com/"), "https://archivalbrewing.com/")
        self.assertEqual(g.mi_site("www.brauereibecker.us/"), "https://www.brauereibecker.us/")
        for raw in ("www.facebook.com127brewing", "facebook.com/profile.php?id=1", "https://x.square.site/", ""):
            self.assertEqual(g.mi_site(raw), "")

    def test_rows(self):
        r = g.mi_beer_rows(MI_PAGE, "src")
        self.assertEqual([(e["name"], e["website"], e["city"]) for e in r],
                         [("Aberrant Ales", "https://www.aberrantales.com/", "Howell"),
                          ("Arbor Brewing Co.", "https://www.arborbrewing.com/", "Ypsilanti")])
        self.assertTrue(all(e["country"] == "US" and e["src"] == "src" for e in r))
        self.assertEqual(g.mi_beer_rows("<html>no list</html>"), [])

    def test_loader_fetches_once_politely(self):
        from unittest import mock
        calls = []

        def fake(u, delay=1.0):
            calls.append((u, delay))
            return MI_PAGE
        with mock.patch.object(g, "fetch", fake):
            self.assertEqual(len(g.SOURCES["mi_beer"][0]()), 2)
        self.assertEqual(calls, [(g.MI_BEER, 2)])
        self.assertEqual(g.SOURCES["mi_beer"][1], "US")


if __name__ == "__main__":
    unittest.main()
