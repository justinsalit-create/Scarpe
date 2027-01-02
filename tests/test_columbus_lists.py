import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import columbus_lists as cl  # noqa: E402


class SamePlace(unittest.TestCase):
    def test_chain_branch_in_other_town_is_not_matched(self):
        e = {"city": "Hilliard", "address": "4138 Main St", "phone": "614-710-1315"}
        r = {"city": "Delaware", "address": "1 S Sandusky St", "phone": "(740) 555-0100"}
        self.assertFalse(cl.same_place(e, r))

    def test_same_town_or_same_street_or_phone_matches(self):
        e = {"city": "Hilliard", "address": "4138 Main St", "phone": "614-710-1315"}
        self.assertTrue(cl.same_place(e, {"city": "Hilliard", "address": "", "phone": ""}))
        self.assertTrue(cl.same_place(e, {"city": "Columbus", "address": "4138 Main Street", "phone": ""}))
        self.assertTrue(cl.same_place(e, {"city": "Columbus", "address": "9 Elm St", "phone": "6147101315"}))

    def test_too_little_to_tell_keeps_domain_match(self):
        e = {"city": "Grandview Heights", "address": "", "phone": ""}
        self.assertTrue(cl.same_place(e, {"city": "Columbus", "address": "945 King Ave", "phone": "614-555-0101"}))


def _knox_page(**rec):
    import html
    import json
    d = {"sections": ["eat-drink"], "categories": ["restaurants-cafes"], "status": "published",
         "title": "The Village Inn", "phone_number": "(740) 427-2112",
         "address_main": {"address_line_1": "102 Gaskin Avenue", "city": "Gambier", "latitude": "40.37",
                          "longitude": "-82.39"},
         "import_url_main": "https://www.villageinngambier.com/?utm=x",
         "import_url_facebook": "https://www.facebook.com/TheVillageInnGambier/", "import_url_instagram": None,
         "external_links": []}
    d.update(rec)
    return '<knox-map :location="' + html.escape(json.dumps(d), quote=True) + '"></knox-map>'


class KnoxPlace(unittest.TestCase):
    def test_eat_drink_place_is_read(self):
        e = cl.knox_place(_knox_page(), "u")
        self.assertEqual(e["name"], "The Village Inn")
        self.assertEqual(e["city"], "Gambier")
        self.assertEqual(e["website"], "https://www.villageinngambier.com/")
        self.assertIn("TheVillageInnGambier", e["facebook"])
        self.assertEqual(e["phone"], "(740) 427-2112")

    def test_not_food_or_outside_knox_is_dropped(self):
        self.assertIsNone(cl.knox_place(_knox_page(sections=["stay"]), "u"))
        self.assertIsNone(cl.knox_place(_knox_page(address_main={"city": "Loudonville"}), "u"))
        self.assertIsNone(cl.knox_place("<html></html>", "u"))

    def test_small_village_filed_under_rest_of_county(self):
        e = cl.knox_place(_knox_page(address_main={"city": "Danville"}), "u")
        self.assertEqual(e["city"], "Rest of Knox County")

    def test_bureau_and_platform_links_not_taken(self):
        e = cl.knox_place(_knox_page(import_url_main="https://www.toasttab.com/x",
                                     import_url_instagram="https://www.instagram.com/visitknoxohio"), "u")
        self.assertEqual(e["website"], "")
        self.assertEqual(e["instagram"], "")


class KnoxClean(unittest.TestCase):
    def _e(self, name, website, facebook=""):
        return {"name": name, "website": website, "facebook": facebook, "category": "Restaurant"}

    def test_wrong_shared_and_chain_sites_cleared(self):
        out = cl.knox_clean([self._e("Centerbean Coffee", "https://www.tablerockgc.com"),
                             self._e("Cindy's Pierogis", "http://www.eatadc.com/"),
                             self._e("Georgetown BBQ", "http://www.eatadc.com/"),
                             self._e("Papa John's Pizza", "https://www.papajohns.com/",
                                     "https://www.facebook.com/papajohns"),
                             self._e("Happy Bean", "http://happybeancoffeeshop.com/")])
        self.assertEqual([e["website"] for e in out], ["", "", "", "", "http://happybeancoffeeshop.com/"])
        self.assertEqual(out[3]["facebook"], "")

    def test_branch_pages_of_one_chain_kept_and_non_food_dropped(self):
        out = cl.knox_clean([self._e("Whit's Frozen Custard of Danville", "https://whitscustard.com/locations/danville"),
                             self._e("Whit's Frozen Custard of Mount Vernon",
                                     "https://whitscustard.com/locations/mount-vernon"),
                             self._e("FitMix Nutrition Studio", "")])
        self.assertEqual(len(out), 2)
        self.assertTrue(all(e["website"] for e in out))
        self.assertEqual(out[0]["category"], "Ice cream")


class MergeGuards(unittest.TestCase):
    def test_names_overlap(self):
        self.assertTrue(cl.names_overlap("The Pub", "The Bad Apple Pub"))
        self.assertFalse(cl.names_overlap("Cindy's Pierogis", "Georgetown BBQ"))

    def test_far_in_bucket(self):
        r = {"lat": "40.4405", "lon": "-82.2594"}
        self.assertTrue(cl.far_in_bucket({"city": "Rest of Knox County", "lat": 40.4097, "lon": -82.3554}, r))
        self.assertFalse(cl.far_in_bucket({"city": "Rest of Knox County", "lat": 40.4405, "lon": -82.2595}, r))
        self.assertFalse(cl.far_in_bucket({"city": "Gambier", "lat": 40.0, "lon": -82.0}, r))
        self.assertFalse(cl.far_in_bucket({"city": "Rest of Knox County"}, r))


def _hh_page(**rec):
    import json
    d = {"@context": "https://schema.org", "@type": "Restaurant", "name": "Maya Burrito Co.",
         "url": "http://www.mayaburritoco.com/", "sameAs": ["https://www.facebook.com/mayaburritoco/",
                                                            "https://www.instagram.com/mayaburritoco/"],
         "address": {"addressLocality": "Logan", "streetAddress": "12 E. Main St."}, "email": "mayaburritoco@gmail.com",
         "geo": {"latitude": 39.5403628, "longitude": -82.4083369}, "telephone": "(740) 380-9773"}
    d.update(rec)
    return '<script type="application/ld+json">' + json.dumps(d) + "</script>"


HH_URL = "https://www.explorehockinghills.com/food-drink/restaurants/x/"


class HockingHills(unittest.TestCase):
    def test_place_record_is_read(self):
        e = cl.hh_place(_hh_page(), HH_URL)
        self.assertEqual((e["name"], e["city"], e["email"], e["website"]),
                         ("Maya Burrito Co.", "Logan", "mayaburritoco@gmail.com", "http://www.mayaburritoco.com/"))
        self.assertIn("instagram.com/mayaburritoco", e["instagram"])
        self.assertEqual(e["category"], "Restaurant")

    def test_outside_ring_clubs_and_category_pages_dropped(self):
        self.assertIsNone(cl.hh_place(_hh_page(address={"addressLocality": "Nelsonville"}), HH_URL))
        self.assertIsNone(cl.hh_place(_hh_page(address={"addressLocality": "McArthur"}), HH_URL))
        self.assertIsNone(cl.hh_place(_hh_page(name="AMVETS Post 1776"), HH_URL))
        self.assertIsNone(cl.hh_place(_hh_page(**{"@type": "ItemList"}), HH_URL))
        e = cl.hh_place(_hh_page(address={"addressLocality": "Rockbridge"}), HH_URL)
        self.assertEqual(e["city"], "Rest of Hocking County")

    def test_bureau_page_chain_page_and_first_email_only(self):
        e = cl.hh_place(_hh_page(url=HH_URL, email="brewery33@aol.com OR amystahl66@gmail.com"), HH_URL)
        self.assertEqual((e["website"], e["email"]), ("", "brewery33@aol.com"))
        e = cl.hh_place(_hh_page(url="https://www.dairyqueen.com/en-us/locations/oh/logan/1/"), HH_URL)
        self.assertEqual(e["website"], "")
        e = cl.hh_place(_hh_page(url="https://www.glenlaurel.com/restaurant/?_ga=2.7"), HH_URL)
        self.assertEqual(e["website"], "https://www.glenlaurel.com/restaurant/")

    def _e(self, name, web="", fb="", em="", phone="", addr="", lat=39.54, lon=-82.41, city="Logan"):
        return {"name": name, "website": web, "facebook": fb, "instagram": "", "email": em, "phone": phone,
                "address": addr, "city": city, "lat": lat, "lon": lon}

    def test_clean_clears_other_business_contacts(self):
        out = cl.hh_clean([
            self._e("The Cave", "https://www.captronspiratepizza.com/", "https://www.facebook.com/captronspiratepizza",
                    "Zach@lazylanecabins.com"),
            self._e("Amy's Simple Sandwiches", "https://brewery33.com/food/", "https://www.facebook.com/BR3W3RY",
                    "amystahl66@gmail.com"),
            self._e("Hocking Hills Fudge", fb="https://www.facebook.com/hockinghillsfudge", em="hockinghills@koa.com"),
            self._e("Pearl's", fb="https://www.facebook.com/profile.php?id=454776697893144"),
            self._e("Inn & Spa at Cedar Falls", "http://www.innatcedarfalls.com/restaurant", em="chef@innatcedarfalls.com"),
            self._e("Urban Grille Pub", "https://innatcedarfalls.com/golf/the-urban-grille/"),
        ])
        self.assertEqual([(e["website"], e["facebook"], e["email"]) for e in out[:2]],
                         [("", "", ""), ("", "", "amystahl66@gmail.com")])
        self.assertEqual((out[2]["facebook"], out[2]["email"]), ("https://www.facebook.com/hockinghillsfudge", ""))
        self.assertTrue(out[3]["facebook"])
        self.assertEqual(out[4]["website"], "http://www.innatcedarfalls.com/restaurant")
        self.assertEqual(out[4]["email"], "chef@innatcedarfalls.com")
        self.assertEqual(out[5]["website"], "")

    def test_clean_drops_catering_copy_and_bad_map_points(self):
        out = cl.hh_clean([
            self._e("The Olde Dutch Restaurant - Catering", phone="(740) 385-1000", addr="12729 St. Rt. 664"),
            self._e("The Olde Dutch Restaurant", phone="(740) 385-1000", addr="12791 St. Rt. 664"),
            self._e("Chelle's 33 Diner", lat=40.98, lon=-85.09, city="Rest of Hocking County"),
            self._e("Hungry Buffalo", addr="12762 Grey St", lat=39.529, lon=-82.431),
            self._e("Shamrock Irish Pub", addr="62 E Main St", lat=39.529, lon=-82.431),
        ])
        self.assertEqual([e["name"] for e in out][:1], ["The Olde Dutch Restaurant"])
        self.assertEqual(len(out), 4)
        self.assertEqual([e["lat"] for e in out[1:]], [None, None, None])
        self.assertEqual(out[0]["lat"], 39.54)


class PrefixGuard(unittest.TestCase):
    def test_prefix_only_name_at_other_address_is_not_matched(self):
        e = {"name": "Hocking Hills Bakery", "address": "1317 West Hunter St.", "phone": "(740) 216-4455"}
        self.assertTrue(cl.prefix_only_conflict(e, {"name": "Hocking Hills Bagel Company",
                                                    "address": "40 North Market Street, Logan", "phone": ""}))
        self.assertFalse(cl.prefix_only_conflict(e, {"name": "Hocking Hills Bakery", "address": "1315 Hunter St W",
                                                     "phone": "(740) 216-4455"}))
        self.assertFalse(cl.prefix_only_conflict(e, {"name": "Hocking Hills Bagel Company", "address": "",
                                                     "phone": ""}))
        self.assertTrue(cl.same_line(e, {"address": "", "phone": "740-216-4455"}))


def _madison_page(name="Casa Jalisco", address="155 West Main Steet, Plain City, OH 43064, US", extra=""):
    import json
    rec = {"@context": "https://schema.org", "@type": "Organization", "name": name, "telephone": "(614) 504-5190",
           "email": "salazar2890@gmail.com", "address": {"@type": "PostalAddress", "streetAddress": address}}
    return ('<html><script type="application/ld+json">' + json.dumps(rec) + '</script><h1>' + name + '</h1>'
            '<a href="/directory">Back</a>' + extra + '<a href="https://www.google.com/maps/search/?api=1">Map</a>'
            '<p>Want your business listed here?</p><a href="https://www.facebook.com/MadisonCountyChamberofCommerce">'
            'f</a><a href="https://www.instagram.com/madisoncountyohio/">i</a><a href="mailto:info@madisoncountyohio.org">'
            '</a></html>')


class MadisonChamber(unittest.TestCase):
    def test_listing_is_read_and_chamber_footer_not_taken(self):
        e = cl.madison_place(_madison_page(extra='<a href="http://www.thecooplondon.com">Website</a>'
                                                 '<a href="https://www.facebook.com/thecooplondon">fb</a>'), "u")
        self.assertEqual((e["name"], e["city"], e["address"], e["email"]),
                         ("Casa Jalisco", "Plain City", "155 West Main Steet", "salazar2890@gmail.com"))
        self.assertEqual(e["website"], "http://www.thecooplondon.com")
        self.assertIn("thecooplondon", e["facebook"])
        self.assertEqual(e["instagram"], "")
        e = cl.madison_place(_madison_page(), "u")
        self.assertEqual((e["website"], e["facebook"], e["instagram"]), ("", "", ""))

    def test_town_outside_ring_dropped_village_bucketed(self):
        self.assertIsNone(cl.madison_place(_madison_page(address="5020 State Route 247, Hillsboro, OH 45133, USA"), "u"))
        self.assertIsNone(cl.madison_place(_madison_page(address="2032 Ranchwood Dr., Lexington, OH 44904, US"), "u"))
        self.assertEqual(cl.madison_place(_madison_page(address="4379 Moorefield Rd, Springfield, OH 45502"),
                                          "u")["city"], "Springfield")
        self.assertEqual(cl.madison_place(_madison_page(address="1 Main St, Sedalia, OH 43151"), "u")["city"],
                         "Rest of Madison County")

    def test_names_cleaned_franchise_office_and_chain_site_dropped(self):
        e = cl.madison_place(_madison_page(name="The Historic Red Brick Tavern (DBA) Stagecoach Hospitality, LLC"), "u")
        self.assertEqual(e["name"], "The Historic Red Brick Tavern")
        self.assertEqual(cl.madison_place(_madison_page(name="Steep Society LLC"), "u")["name"], "Steep Society")
        self.assertIsNone(cl.madison_place(_madison_page(name="Holowicki Enterprises, McDonalds"), "u"))
        e = cl.madison_place(_madison_page(name="Starbucks Coffee",
                                           extra='<a href="https://www.starbucks.com/store-locator">w</a>'), "u")
        self.assertEqual(e["website"], "")


class SameStreetNameStart(unittest.TestCase):
    def test_name_starts(self):
        self.assertTrue(cl.name_starts("Los Mariachis", "Los Mariachis Mexican Restaurant"))
        self.assertTrue(cl.name_starts("Casa Jalisco Plain City", "Casa Jalisco"))
        self.assertFalse(cl.name_starts("Little Caesars Pizza", "Los Mariachis Mexican Restaurant"))
        self.assertFalse(cl.name_starts("Bar", "Bar Five Eleven"))  # too short to tell

    def test_merge_matches_same_street_and_name_start(self):
        import csv
        import json
        import tempfile
        from londonfood import validate
        import shutil
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, "lists"))
        fields = ["name", "email", "instagram", "website", "contact_form_url", "phone", "address", "city",
                  "category", "source", "verified_date", "facebook", "other_emails", "form_status", "lat", "lon"]
        rows = [{"name": "Casa Jalisco Plain City", "address": "155 W Main St", "city": "Plain City",
                 "email": "casajalisco5445@gmail.com", "phone": "(419) 341-9720"},
                {"name": "Little Caesars Pizza", "address": "289 Lafayette St", "city": "London", "phone": ""},
                {"name": "Los Mariachis Mexican Restaurant", "address": "289 Lafayette St, London", "city": "London"}]
        with open(os.path.join(d, "columbus_claude_master.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows([{k: r.get(k, "") for k in fields} for r in rows])
        entries = [{"name": "Casa Jalisco", "email": "salazar2890@gmail.com", "website": "", "phone": "(614) 504-5190",
                    "address": "155 West Main Steet", "city": "Plain City", "source": "u1"},
                   {"name": "Los Mariachis", "email": "antonio.escamilla46@gmail.com", "website": "",
                    "phone": "(937) 471-0326", "address": "289 Lafayette St., Suite E & F", "city": "London",
                    "source": "u2"}]
        json.dump(entries, open(os.path.join(d, "lists", "madison_chamber.json"), "w"))

        class MX:
            def __init__(self, *a):
                pass

            def check(self, em):
                return "valid"
        saved = (cl.OUT, cl.LISTS, cl.CACHE, validate.MXChecker)
        cl.OUT, cl.LISTS, cl.CACHE, validate.MXChecker = d, os.path.join(d, "lists"), d, MX
        try:
            cl.merge(["madison_chamber"])
        finally:
            cl.OUT, cl.LISTS, cl.CACHE, validate.MXChecker = saved
        got = list(csv.DictReader(open(os.path.join(d, "columbus_claude_master.csv"))))
        self.assertEqual(len(got), 3)  # nothing added
        self.assertEqual(got[0]["email"], "casajalisco5445@gmail.com")
        self.assertIn("salazar2890@gmail.com", got[0]["other_emails"])
        self.assertEqual(got[1]["email"], "")  # Little Caesars at the same strip-mall address is untouched
        self.assertEqual(got[2]["email"], "antonio.escamilla46@gmail.com")


def _gahanna_page(name="Nostalgia Brewing", addr="81 Mill St Suite 150, Gahanna, OH  43230",
                  map_href="https://g.page/NostalgiaBrewing?share", extra=""):
    return ('<script type="application/ld+json">{"@type": "LocalBusiness", "name": "Visit Gahanna",'
            ' "telephone": "(614) 418-9114"}</script>'
            '<ul class="breadcrumbs-custom-path"><li>Destinations</li></ul>'
            f'<h3>{name}</h3><div>About us.</div>'
            '<span class="icon"><i class="fa fa-map-marker"></i></span>'
            f'<h4><a href="{map_href}" target="_blank">{addr}</a></h4>'
            '<i class="fa fa-phone"></i><h4><a href="tel:6149347039">614-934-7039</a></h4>'
            f'{extra}<div>Explore Further</div>'
            '<footer><a href="mailto:info@visitgahanna.com">x</a><a href="https://www.facebook.com/VisitGahanna">f</a>'
            '</footer>')


class VisitGahanna(unittest.TestCase):
    def test_listing_box_not_bureau_schema(self):
        e = cl.gahanna_place(_gahanna_page(extra='<a href="mailto:info@nostalgiabrewing.com">info@nostalgiabrewing.com'
                                                 '</a><a href="https://www.nostalgiabrewing.com/" target="_blank">'
                                                 'View Website</a>'), "u", "Brewery")
        self.assertEqual((e["name"], e["city"], e["address"], e["phone"], e["email"], e["website"], e["category"]),
                         ("Nostalgia Brewing", "Gahanna", "81 Mill St Suite 150", "6149347039",
                          "info@nostalgiabrewing.com", "https://www.nostalgiabrewing.com/", "Brewery"))
        self.assertEqual(e["facebook"], "")

    def test_town_from_address_and_goo_gl_link(self):
        e = cl.gahanna_place(_gahanna_page(addr="4640 Wyandotte Dr., Columbus, OH  43230",
                                           map_href="https://goo.gl/maps/abc"), "u")
        self.assertEqual(e["city"], "Columbus")
        self.assertIsNone(cl.gahanna_place(_gahanna_page(addr="1 Main St, Nowhereville, OH 43000"), "u"))

    def test_branch_suffix_chain_site_and_non_venue(self):
        e = cl.gahanna_place(_gahanna_page(name="United Dairy Farmers - Cherry Bottom Rd.",
                                           extra='<a href="https://www.udfinc.com/" target="_blank">View Website</a>'),
                             "u")
        self.assertEqual((e["name"], e["website"]), ("United Dairy Farmers", ""))
        self.assertIsNone(cl.gahanna_place(_gahanna_page(name="Simple Times Mixers"), "u"))
        self.assertIsNone(cl.gahanna_place("<html>no listing</html>", "u"))



def _logan_cell(name, addr, href):
    return ('<td class="wsite-multicol-col" style="width:50%">'
            f'<h2 class="wsite-content-title">{name}</h2>'
            f'<h2 class="wsite-content-title"><em><font size="3">{addr}</font></em></h2>'
            '<div class="paragraph">About the place.</div>'
            f'<a class="wsite-button wsite-button-small" href="{href}" target="_blank"><span>Visit Website</span></a>'
            '</td>')


class VisitLogan(unittest.TestCase):
    def test_town_from_end_of_address(self):
        self.assertEqual(cl.logan_town("2527 US 68 South, Suite 4, Bellefontaine"),
                         ("2527 US 68 South, Suite 4", "Bellefontaine"))
        self.assertEqual(cl.logan_town("13627 St. Rt. 235-Lakeview"), ("13627 St. Rt. 235", "Rest of Logan County"))
        self.assertEqual(cl.logan_town("11977 State Route 235, Lakeview, OH 43331"),
                         ("11977 State Route 235", "Rest of Logan County"))
        self.assertEqual(cl.logan_town("302 W Main St, Russels Point"), ("302 W Main St", "Rest of Logan County"))
        self.assertEqual(cl.logan_town("100 Main St, Sidney"), ("", ""))  # outside the ring
        self.assertEqual(cl.logan_town("Indian Lake area"), ("", ""))  # a section title, not an address
        self.assertEqual(cl.logan_town("1 Main St, Logan"), ("", ""))  # Logan town is in Hocking County

    def test_cells_links_and_case(self):
        page = (_logan_cell("vicario&#39;s pizza &amp; pasta", "1141 South Main St, Bellefontaine",
                            "https://www.example-vp.com/?fbclid=abc")
                + _logan_cell("&#8203;DONUT SHOP", "104 E Main St Russells Point",
                              "https://www.facebook.com/profile.php?id=100057611975048")
                + _logan_cell("Jac N Do's Pizza", "302 W Main St, Russels Point", "tel:9378432222")
                + _logan_cell("The Root Beer Stand", "8080 Oh-366, Russells Point",
                              "https://order.toasttab.com/online/x")
                + _logan_cell("Cassano's", "424 E Main St, Russells Point", "https://www.cassanos.com/"))
        es = cl.logan_cells(page, "u", "Restaurant")
        self.assertEqual([e["name"] for e in es], ["Vicario's Pizza & Pasta", "Donut Shop", "Jac N Do's Pizza",
                                                   "The Root Beer Stand", "Cassano's"])
        self.assertEqual(es[0]["website"], "https://www.example-vp.com/")
        self.assertEqual(es[1]["facebook"], "https://www.facebook.com/profile.php?id=100057611975048")
        self.assertEqual(es[2]["phone"], "9378432222")
        self.assertEqual((es[3]["website"], es[4]["website"]), ("", ""))  # ordering platform, chain head office

    def test_dedupe_same_name_page_or_address(self):
        base = {"email": "", "instagram": "", "phone": "", "city": "Rest of Logan County", "category": "Restaurant",
                "lat": None, "lon": None, "source": "u", "website": ""}
        es = [dict(base, name="Tilton Hilton", address="10861 Twp. Rd. 293", facebook="https://www.facebook.com/TH"),
              dict(base, name="Tilton Hilton Ice Cream", address="10861 Township Rd 293",
                   facebook="https://www.facebook.com/th"),
              dict(base, name="Acheson's Resort", address="9050 Acheson's Resort Street", facebook=""),
              dict(base, name="ACHESON'S RESORT", address="950 Acheson Resort St", facebook="https://www.facebook.com/A"),
              dict(base, name="Bobbers", address="15641 State Route 235", facebook=""),
              dict(base, name="Bobbers Drive Thru", address="15641 St. Rt. 235", facebook="")]
        out = cl.logan_dedupe(es)
        self.assertEqual([e["name"] for e in out], ["Tilton Hilton", "Acheson's Resort", "Bobbers"])
        self.assertEqual(out[1]["facebook"], "https://www.facebook.com/A")


class SameAddressNames(unittest.TestCase):
    def test_state_rt_and_st_rt_are_routes(self):
        self.assertEqual(cl.street_key("7439 State Rt 366 At Moundwood"), "7439route366")
        self.assertEqual(cl.street_key("7439 St. Rt. 366"), "7439route366")
        self.assertEqual(cl.street_key("12 St Clair Ave"), "12st")

    def test_names_at_one_address(self):
        self.assertTrue(cl.same_address_names("2g's Barbeque", "2Gs"))
        self.assertTrue(cl.same_address_names("Dairy Corner", "Belle Center Dairy Corner"))
        self.assertTrue(cl.same_address_names("Bobbers Drive Thru & Deli", "Bobbers Pizzeria and Drive-Thru"))
        self.assertTrue(cl.same_address_names("La Pizzeria", "La Pizzeria Restaurant"))
        self.assertFalse(cl.same_address_names("Pizza Hut", "Pizza King"))
        self.assertFalse(cl.same_address_names("La Fogata", "La Playa Azul"))
        self.assertFalse(cl.same_address_names("Subway", "Taco Bell"))


class UptownWesterville(unittest.TestCase):
    PAGE = ('<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"WebPage",'
            '"name":"Uptown Westerville Inc"}]}</script>'
            '<script type="application/ld+json">{"@context":"https://schema.org","@type":"LocalBusiness",'
            '"name":"Fattey Beer Company","telephone":"(614) 392-1671","sameAs":["https://fatteybeer.com/",'
            '"https://www.facebook.com/fatteybeer","https://www.instagram.com/fatteybeer/",'
            '"https://www.facebook.com/UptownWvilleInc"],"address":{"@type":"PostalAddress",'
            '"streetAddress":"79 S. State St.","addressLocality":"Westerville","postalCode":"43081"}}</script>')

    def test_reads_the_venue_block_not_the_site_block(self):
        e = cl.uwi_place(self.PAGE, "https://uptownwestervilleinc.com/places/fattey-beer-company/")
        self.assertEqual(e["name"], "Fattey Beer Company")
        self.assertEqual((e["city"], e["address"], e["phone"]), ("Westerville", "79 S. State St.", "(614) 392-1671"))
        self.assertEqual(e["website"], "https://fatteybeer.com/")
        self.assertEqual(e["facebook"], "https://www.facebook.com/fatteybeer")
        self.assertEqual(e["instagram"], "https://www.instagram.com/fatteybeer/")
        self.assertEqual(e["email"], "")

    def test_chain_site_cleared_and_other_town_dropped(self):
        dq = self.PAGE.replace("Fattey Beer Company", "Dairy Queen").replace("https://fatteybeer.com/",
                                                                              "https://www.dairyqueen.com/")
        self.assertEqual(cl.uwi_place(dq, "u")["website"], "")
        far = self.PAGE.replace('"addressLocality":"Westerville"', '"addressLocality":"Cleveland"')
        self.assertIsNone(cl.uwi_place(far, "u"))
        self.assertIsNone(cl.uwi_place("<html>no data</html>", "u"))


if __name__ == "__main__":
    unittest.main()


class DowntownMansfield(unittest.TestCase):
    PAGE = ('<table><thead><tr class="HhUW1z wixui-table__row" role="row"><th>ORGANIZATION</th><th>ADDRESS</th>'
            '<th>PHONE NUMBER</th></tr></thead><tbody>'
            '<tr class="s7Zxfb wixui-table__row" role="row"><td class="c"><a data-testid="linkElement" '
            'href="https://hudsonandessex.com/" target="_blank"><div>Hudson &amp; Essex</div></a></td>'
            '<td class="c"><div><div>51 East Fourth Street</div></div></td><td class="c"><div>419-513-5151</div></td></tr>'
            '<tr class="s7Zxfb wixui-table__row" role="row"><td class="c"><a href="https://www.facebook.com/RelaxItsJustCoffee">'
            '<div>Relax It&#x27;s Just Coffee</div></a></td><td class="c"><div>105 North Diamond Street</div></td>'
            '<td class="c"><div>419-522-1521</div></td></tr>'
            '<tr class="s7Zxfb wixui-table__row" role="row"><td class="c"><a href="https://www.instagram.com/clubhouse419/">'
            '<div>The Clubhouse</div></a></td><td class="c"><div>29 East Fourth Street</div></td>'
            '<td class="c"><div>419-775-5797</div></td></tr>'
            '<tr class="s7Zxfb wixui-table__row" role="row"><td class="c"><a href="https://www.downtownmansfield.com/events">'
            '<div>Swavory</div></a></td><td class="c"><div>21 East Temple Court</div></td>'
            '<td class="c"><div>567-560-8237</div></td></tr></tbody></table>')

    def test_rows_split_links_by_kind(self):
        rows = {e["name"]: e for e in cl.dmi_rows(self.PAGE, "u")}
        self.assertEqual(set(rows), {"Hudson & Essex", "Relax It's Just Coffee", "The Clubhouse", "Swavory"})
        self.assertEqual(rows["Hudson & Essex"]["website"], "https://hudsonandessex.com/")
        self.assertEqual(rows["Hudson & Essex"]["city"], "Mansfield")
        self.assertEqual(rows["Relax It's Just Coffee"]["facebook"], "https://www.facebook.com/RelaxItsJustCoffee")
        self.assertEqual(rows["The Clubhouse"]["instagram"], "https://www.instagram.com/clubhouse419/")
        self.assertEqual(rows["The Clubhouse"]["website"], "")
        self.assertEqual(rows["Swavory"]["website"], "")  # the organisation's own page is never a venue's
        self.assertEqual(rows["Swavory"]["phone"], "567-560-8237")


class SkipDomains(unittest.TestCase):
    def test_short_platform_names_only_match_whole_domains(self):
        for own in ("https://hudsonandessex.com/", "http://www.spiritroomphx.com", "https://woodstockbakery.com/",
                    "https://bigapple.com/", "https://presyncafe.com/"):
            self.assertIsNone(cl.SKIP_DOMAINS.search(own), own)
        for platform in ("https://x.com/venue", "https://www.exploretock.com/venue", "https://resy.com/cities/cmh",
                         "https://www.tock.com/v", "https://apple.com/maps", "https://www.facebook.com/v"):
            self.assertIsNotNone(cl.SKIP_DOMAINS.search(platform), platform)

    def test_hex_apostrophe_is_unescaped(self):
        self.assertEqual(cl.html_text("Uncle John&#x27;s Place"), "Uncle John's Place")


class VisitDublin(unittest.TestCase):
    DATA = ('{"latitude":40.0908726,"longitude":-83.0911818,"recid":828,"title":"Bubbakoo&#39;s Burritos",'
            '"primaryCategory":{"primary":true,"subcatname":"Mexican","catname":"Restaurants","catid":2},'
            '"phone":"(614) 689-0555","address1":"6048 Sawmill Rd.","weburl":"https://www.bubbakoos.com/",'
            '"city":"Dublin","social":[{"value":"https://www.facebook.com/bubbakoos","smserviceid":4},'
            '{"value":"https://www.instagram.com/bubbakoos/","smserviceid":13},'
            '{"value":"https://www.facebook.com/DublinCVB","smserviceid":4}]}')
    PAGE = ('<a href="https://www.facebook.com/DublinCVB">x</a><a href="https://www.instagram.com/visitdublinohio/">'
            '</a><script>\n\t\tvar data = ' + DATA + ';\n\n\t\tvar cityStateZip = "Dublin, OH 43017";</script>')

    def test_reads_the_listing_record(self):
        e = cl.vdo_place(self.PAGE, "https://www.visitdublinohio.com/listing/bubbakoos-burritos/828/")
        self.assertEqual(e["name"], "Bubbakoo's Burritos")
        self.assertEqual((e["city"], e["address"], e["phone"]), ("Dublin", "6048 Sawmill Rd.", "(614) 689-0555"))
        self.assertEqual(e["website"], "https://www.bubbakoos.com/")
        self.assertEqual(e["facebook"], "https://www.facebook.com/bubbakoos")
        self.assertEqual(e["instagram"], "https://www.instagram.com/bubbakoos/")
        self.assertEqual((e["lat"], e["email"]), (40.0908726, ""))

    def test_non_food_other_town_and_no_record_dropped(self):
        art = self.PAGE.replace('"catname":"Restaurants"', '"catname":"Arts & Culture"').replace("Mexican", "Public Art").replace("Burritos", "Barber Shop")
        self.assertIsNone(cl.vdo_place(art, "u"))
        far = self.PAGE.replace('"city":"Dublin"', '"city":"Cleveland"')
        self.assertIsNone(cl.vdo_place(far, "u"))
        self.assertIsNone(cl.vdo_place("<html>no data</html>", "u"))

    def test_own_links_never_a_venue_site(self):
        own = self.PAGE.replace("https://www.bubbakoos.com/", "https://www.visitdublinohio.com/restaurants/")
        self.assertEqual(cl.vdo_place(own, "u")["website"], "")

    def test_museum_and_golf_club_dropped(self):
        for n in ("COSI", "Ohio History Center", "Golf Club of Dublin", "Cameron Mitchell Restaurants"):
            self.assertIsNone(cl.vdo_place(self.PAGE.replace("Bubbakoo&#39;s Burritos", n), "u"), n)


class SamePlaceBranches(unittest.TestCase):
    def test_two_branches_in_one_town_on_one_site_are_not_matched(self):
        e = {"city": "Dublin", "address": "6830 Perimeter Loop Road", "phone": "(614) 799-0065"}
        r = {"city": "Dublin", "address": "337 W Bridge St", "phone": "614-764-0702"}
        self.assertFalse(cl.same_place(e, r))
        self.assertTrue(cl.same_place(e, dict(r, phone="")))  # one side unknown: still the same town's venue
        self.assertTrue(cl.same_place(e, dict(r, address="6830 Perimeter Loop Rd")))


class BranchLabels(unittest.TestCase):
    def test_branch_labels_do_not_split_one_venue(self):
        self.assertEqual(cl.branch_base("El Vaquero - Perimeter"), "El Vaquero")
        self.assertEqual(cl.branch_base("El Vaquero (Dublin)"), "El Vaquero")
        self.assertTrue(cl.same_address_names("El Vaquero - Perimeter", "El Vaquero (Dublin)"))
        self.assertFalse(cl.same_address_names("Tim Hortons - Perimeter", "Wendy's"))
        self.assertFalse(cl.same_address_names("Pizza Hut - Sawmill", "Pizza King (Sawmill)"))

    def test_ordering_platform_is_not_a_venue_site(self):
        self.assertTrue(cl.SKIP_DOMAINS.search("https://order.online/business/third-base-pinthouse-398010"))
        self.assertFalse(cl.SKIP_DOMAINS.search("https://www.bordeorder.online.com/"))


class DowntownChillicothe(unittest.TestCase):
    @staticmethod
    def item(i, name, area, phone, cat, extra=""):
        return (f'<div class="item" data-id="{i}"><div class="row"><div class="col-xs-8 data-section">'
                f'<div class="title-item"><p class="p-title">{name}</p></div><div class="addr-sec">'
                f'<p class="p-area">{area}</p>'
                + (f'<p class="p-area"><span class="glyphicon icon-phone-outline"></span> Phone: {phone}</p>' if phone else "")
                + f'{extra}<p class="p-category"><span class="glyphicon icon-tag"></span> {cat}</p></div></div></div></div>')

    PAGE = ("<div id=\"asl-list\">"
            + item.__func__(448, "Carl's Town House", "95 W 2nd <br> Chillicothe, Ohio, 45601", "740-773-1660", "Dining")
            + item.__func__(451, "Fire &amp; Stone Pizzeria", "98 N Paint <br> Chillicothe, Ohio, 45601", "740-771-4592",
                            "Dining", '<a href="https://www.fireandstonepizza.com/">Website</a>'
                            '<a href="https://www.facebook.com/downtownchillicotheohio">x</a>')
            + item.__func__(676, "104 N Paint St", "104 N Paint St <br> Chillicothe, Ohio, 45601",
                            "7402538873 or 7404667608", "Available Spaces")
            + item.__func__(900, "Main Street Salon", "9 E Main <br> Chillicothe, OH, 45601", "740-555-0100",
                            "Health/Beauty")
            + item.__func__(968, "Fork Off", "17 E Main <br> Chillicothe, OH, 45601", "", "Dining")
            + item.__func__(969, "Fork Off", "17 E Main <br> Chillicothe, OH, 45601", "", "Dining")
            + item.__func__("{{:id}}", "{{:title}}", "{{:address}}", "{{:phone}}", "Dining") + "</div>")

    def test_reads_dining_items_only(self):
        rows = {e["name"]: e for e in cl.dch_items(self.PAGE)}
        self.assertEqual(set(rows), {"Carl's Town House", "Fire & Stone Pizzeria", "Fork Off"})
        self.assertEqual((rows["Carl's Town House"]["address"], rows["Carl's Town House"]["city"],
                          rows["Carl's Town House"]["phone"]), ("95 W 2nd", "Chillicothe", "740-773-1660"))
        self.assertEqual(rows["Fork Off"]["phone"], "")

    def test_venue_link_kept_organisation_link_never(self):
        e = [e for e in cl.dch_items(self.PAGE) if e["name"].startswith("Fire")][0]
        self.assertEqual(e["website"], "https://www.fireandstonepizza.com/")
        self.assertEqual(e["facebook"], "")  # the organisation's own Facebook page is not the venue's

    def test_repeated_item_and_template_dropped(self):
        names = [e["name"] for e in cl.dch_items(self.PAGE)]
        self.assertEqual(names.count("Fork Off"), 1)
        self.assertFalse(any("{{" in n for n in names))

    def test_first_of_two_phone_numbers(self):
        pg = self.item(1, "Rost Coffee", "97 E 2nd <br> Chillicothe, Ohio, 45601", "7402538873 or 7404667608", "Dining")
        self.assertEqual(cl.dch_items(pg)[0]["phone"], "7402538873")


class DowntownBellefontaine(unittest.TestCase):
    ORG = ('<script type="application/ld+json">{"@context": "https://schema.org", "@graph": [{"@type": "Organization",'
           ' "name": "Downtown Bellefontaine", "sameAs": ["https://www.facebook.com/downtownbellefontaine"]}]}</script>')
    HEADER = ('<a href="https://www.facebook.com/downtownbellefontaine">f</a>'
              '<a href="https://www.experiencelogancounty.com/">Logan</a>')

    @classmethod
    def page(cls, name, street, town, box):
        biz = ('<script type="application/ld+json">{"@context": "https://schema.org", "@type": "LocalBusiness", '
               f'"name": "{name}", "address": {{"@type": "PostalAddress", "streetAddress": "{street}", '
               f'"addressLocality": "{town}", "addressRegion": "OH"}}, '
               '"geo": {"@type": "GeoCoordinates", "latitude": 40.3593566, "longitude": -83.7596891}}</script>')
        return (cls.ORG + biz + cls.HEADER + '<h2>Contact Information</h2><div>' + box + '</div>'
                '<p>Is this your business?</p><a href="https://x.com/mostloveableoh">x</a>'
                '<a href="https://smallnation.com">Small Nation</a>')

    def test_reads_listing_and_contact_box(self):
        box = ('<p>211 South Main Street</p><a href="https://www.google.com/maps/dir/?api=1&destination=211">Go</a>'
               '<a href="tel:9374049128">9374049128</a><a href="mailto:cheers@brewfontaine.com">cheers@</a>'
               '<a href="https://www.brewfontaine.com/"> www.brewfontaine.com </a>'
               '<a href="https://www.facebook.com/brewfontaine">f</a><a href="https://instagram.com/brewfontaine">i</a>')
        e = cl.dbp_place(self.page("Brewfontaine", "211 South Main Street", "Bellefontaine", box), "u")
        self.assertEqual((e["name"], e["address"], e["city"], e["phone"], e["email"]),
                         ("Brewfontaine", "211 South Main Street", "Bellefontaine", "9374049128",
                          "cheers@brewfontaine.com"))
        self.assertEqual((e["website"], e["facebook"], e["instagram"]),
                         ("https://www.brewfontaine.com/", "https://www.facebook.com/brewfontaine",
                          "https://instagram.com/brewfontaine"))
        self.assertAlmostEqual(e["lat"], 40.3593566)

    def test_organisation_links_never_taken(self):
        e = cl.dbp_place(self.page("The Naked Goat", "114 E Court Ave", "Bellefontaine",
                                   '<a href="https://www.instagram.com/thenakedgoatdowntown/">i</a>'), "u")
        self.assertEqual((e["website"], e["facebook"], e["phone"], e["email"]),
                         ("", "", "", ""))  # header / footer links are outside the contact box
        self.assertEqual(e["instagram"], "https://www.instagram.com/thenakedgoatdowntown/")

    def test_chain_head_office_and_listing_pages_are_not_the_venue_site(self):
        for link in ("https://www.whitscustard.com/", "https://www.wespendlocal.com/flyingpepper.html"):
            e = cl.dbp_place(self.page("Whit's Frozen Custard", "112 South Main Street", "Bellefontaine",
                                       f'<a href="{link}">site</a>'), "u")
            self.assertEqual(e["website"], "")

    def test_town_outside_the_ring_dropped(self):
        self.assertIsNone(cl.dbp_place(self.page("Somewhere Diner", "1 Main St", "Toledo", ""), "u"))

    def test_category_links_only_business_pages(self):
        pg = ('<a href="https://www.downtownbellefontaine.com/businesses/2gs-bbq">a</a>'
              '<a href="https://www.downtownbellefontaine.com/businesses/2gs-bbq">again</a>'
              '<a href="https://www.downtownbellefontaine.com/businesses/category/food-drink">cat</a>'
              '<a href="https://www.downtownbellefontaine.com/businesses?page=2">p2</a>'
              '<a href="https://www.downtownbellefontaine.com/businesses/brewfontaine">b</a>')
        self.assertEqual(cl.dbp_links(pg), ["https://www.downtownbellefontaine.com/businesses/2gs-bbq",
                                            "https://www.downtownbellefontaine.com/businesses/brewfontaine"])


class VisitFayette(unittest.TestCase):
    @staticmethod
    def card(name, street, town, phone="740-335-1468", link=None):
        inner = ('<div class="serv_card_info margin_btn_50"><div class="serv_card_info_text">'
                 f'<h2 class="serv_card_title" style="font-size: 18px;">{name}</h2><div class="serv_card_short">'
                 f'<p class="address">\n{street},\n <br />\n{town}, OH 43160 </p>'
                 + (f'<p class="phone">{phone}</p>' if phone else '') + '</div></div></div>')
        if link:
            inner = f'<a class="quest-tracked-website" href="{link}" target="_blank">{inner}</a>'
        return '<div class="col-md-4">' + inner + '</div>'

    def test_reads_card_and_drops_tracking_query(self):
        pg = ('<a href="https://www.facebook.com/visitfayco/">f</a>'
              + self.card("The Willow", "203 Glenn Ave.", "Washington CH",
                          link="http://www.thewillowrestaurant.com/?utm_source=Fayette-County-Visitors-Bureau"
                               "&amp;utm_medium=FCVB-Listing"))
        (e,) = cl.fcvb_cards(pg, "u")
        self.assertEqual((e["name"], e["address"], e["city"], e["phone"], e["website"], e["facebook"]),
                         ("The Willow", "203 Glenn Ave.", "Washington Court House", "740-335-1468",
                          "http://www.thewillowrestaurant.com/", ""))

    def test_facebook_link_and_curly_apostrophe(self):
        (e,) = cl.fcvb_cards(self.card("Horney&#x2019;s Barbeque", "1270 US Hwy 22 NW", "Washington CH",
                                       link="https://www.facebook.com/Horneys-Barbeque-189841774482217/"
                                            "?epa=SEARCH_BOX?utm_source=Fayette-County-Visitors-Bureau"), "u")
        self.assertEqual(e["name"], "Horney's Barbeque")
        self.assertEqual((e["website"], e["facebook"]),
                         ("", "https://www.facebook.com/Horneys-Barbeque-189841774482217/"))

    def test_profile_id_link_kept_whole(self):
        (e,) = cl.fcvb_cards(self.card("Mugs & Jugs Draft House", "1309 Old US Rte. 35", "Washington CH",
                                       link="https://www.facebook.com/profile.php?id=61575228178381"), "u")
        self.assertEqual(e["facebook"], "https://www.facebook.com/profile.php?id=61575228178381")

    def test_villages_and_outside_ring(self):
        pg = (self.card("Joomak", "10 S. Main St.", "Jeffersonville") + self.card("Diner", "1 Main St", "Sabina")
              + self.card("Country Cakes & Bakes", "409 W. Front St.", "New Holland", phone=""))
        got = cl.fcvb_cards(pg, "u")
        self.assertEqual([(e["name"], e["city"], e["phone"]) for e in got],
                         [("Joomak", "Rest of Fayette County", "740-335-1468"),
                          ("Country Cakes & Bakes", "New Holland", "")])

    def test_chain_head_office_not_venue_site(self):
        (e,) = cl.fcvb_cards(self.card("Roosters", "120 Crossings Dr.", "Washington CH",
                                       link="http://www.roosterswings.com?utm_source=x"), "u")
        self.assertEqual(e["website"], "")


class NriDistricts(unittest.TestCase):
    AD = "https://www.arenadistrict.com/listing/"

    def ad_page(self, slug, rec_cat="food", social=""):
        recs = ('{"id":1,"lat":39.97,"lng":-83.0,"icon":"x","category":"apartment","name":"Arena Crossing",'
                '"detailPageUrl":"https:\\/\\/www.arenadistrict.com\\/listing\\/arena-crossing\\/","address":"423 N Front St",'
                '"phone":"(866) 558-4282","website":{"title":"a","url":"https:\\/\\/www.arenacrossing.com\\/"},'
                '"hours":[],"open_24":false,"cta":false},'
                '{"id":2,"lat":39.9711,"lng":-83.0046,"icon":"x","category":"%s","name":"Moran&#8217;s Bar & Grille",'
                '"detailPageUrl":"https:\\/\\/www.arenadistrict.com\\/listing\\/%s\\/","address":"415 N Front St, 199<br \\/>\\r\\n'
                'Columbus, OH 43215","phone":"(614) 972-7170","website":{"title":"m","url":"https:\\/\\/www.moransbarandgrille.com\\/"},'
                '"hours":[],"open_24":false,"cta":false}') % (rec_cat, slug)
        return ('<script>var listings = [' + recs + '];</script><div class="directory-details__social">' + social
                + '</div><footer><a href="https://www.facebook.com/ArenaDistrict">f</a>'
                  '<a href="https://www.instagram.com/arenadistrict/">i</a></footer>')

    def test_reads_own_record_and_social_box_only(self):
        e = cl.ad_place(self.ad_page("morans-bar-grille", social='<a href="https://www.facebook.com/moransbarandgrille">f</a>'),
                        self.AD + "morans-bar-grille/")
        self.assertEqual((e["name"], e["address"], e["phone"], e["website"], e["facebook"], e["instagram"], e["city"]),
                         ("Moran's Bar & Grille", "415 N Front St, 199", "(614) 972-7170",
                          "https://www.moransbarandgrille.com/", "https://www.facebook.com/moransbarandgrille", "",
                          "Columbus"))
        self.assertAlmostEqual(e["lat"], 39.9711)

    def test_non_food_record_or_other_page_is_none(self):
        self.assertIsNone(cl.ad_place(self.ad_page("morans-bar-grille", rec_cat="venue"), self.AD + "morans-bar-grille/"))
        self.assertIsNone(cl.ad_place(self.ad_page("morans-bar-grille"), self.AD + "somewhere-else/"))

    def test_grandview_yard_details_box(self):
        pg = ('<title>Agap\u00e9 Mediterranean &#8211; Grandview Yard | Grandview Heights, OH</title>'
              '<a href="https://www.facebook.com/GrandviewYard/">f</a><div class="details_contact">'
              '<div class="contact_address line-1">\n 855 Third Avenue\t</div><div class="contact_phone">\n614-407-1266 </div>'
              '<div class="contact_social"><a href="http://eatagape.com/">eatagape.com</a>'
              '<a href="https://www.facebook.com/eatagape/">f</a><a href="https://www.instagram.com/eatagape/">i</a></div>'
              '</div><div class="details_content"><p>x</p></div><a href="https://apartmentsattheyard.com/">a</a>')
        e = cl.gy_place(pg, "u")
        self.assertEqual((e["name"], e["address"], e["phone"], e["website"], e["facebook"], e["instagram"], e["city"]),
                         ("Agap\u00e9 Mediterranean", "855 Third Avenue", "614-407-1266", "http://eatagape.com/",
                          "https://www.facebook.com/eatagape/", "https://www.instagram.com/eatagape/", "Grandview Heights"))

    def test_links(self):
        pg = ('<a href="https://www.arenadistrict.com/listing/r-bar-arena/">a</a>'
              '<a href="https://www.arenadistrict.com/listing/r-bar-arena">b</a>'
              '<a href="https://www.arenadistrict.com/listing_type/food/">c</a>')
        self.assertEqual(cl.nri_links(pg, cl.AD_BASE, "listing"), ["https://www.arenadistrict.com/listing/r-bar-arena/"])

    def test_chain_head_office_links_cleared(self):
        e = cl.nri_unchain({"website": "https://www.jimmyjohns.com/", "facebook": "https://www.facebook.com/RodizioGrill/",
                            "instagram": "https://www.instagram.com/rodiziogrillcbus/"})
        self.assertEqual((e["website"], e["facebook"], e["instagram"]),
                         ("", "", "https://www.instagram.com/rodiziogrillcbus/"))
        e = cl.nri_unchain({"website": "", "facebook": "https://www.facebook.com/sunnystreetcafearena/",
                            "instagram": "https://www.instagram.com/sunnystreetcafe/"})
        self.assertEqual((e["facebook"], e["instagram"]), ("https://www.facebook.com/sunnystreetcafearena/", ""))


class OpenBreweryDB(unittest.TestCase):
    def _b(self, **kw):
        b = {"id": "x1", "name": "Loose Rail Brewing", "brewery_type": "micro", "address_1": "37 W Waterloo St",
             "city": "Canal Winchester", "state_province": "Ohio", "postal_code": "43110-1131",
             "latitude": 39.8428, "longitude": -82.8049, "phone": "6143216634",
             "website_url": "http://www.looserailbrewing.com"}
        b.update(kw)
        return b

    def test_site_tidied_or_refused(self):
        self.assertEqual(cl.obdb_site("https://www.sciotodowns.com/venue/brew-brothers?utm_source=gmb"),
                         "https://www.sciotodowns.com/venue/brew-brothers")
        self.assertEqual(cl.obdb_site("http://wwww.actualbeer.com"), "")  # mistyped host: left out, not corrected
        self.assertEqual(cl.obdb_site("https://www.facebook.com/somebrewery"), "")
        self.assertEqual(cl.obdb_site("http://elevatorbrewery.com"), "")  # refused by hand: parked domain
        self.assertEqual(cl.obdb_site(None), "")

    def test_ring_only_and_open_types_only(self):
        import h3
        cell = h3.latlng_to_cell(39.8428, -82.8049, 7)
        ledger, towns = {cell: "Canal Winchester"}, {"Canal Winchester", "Pickerington"}
        got = cl.obdb_entries([self._b(), self._b(brewery_type="closed"), self._b(brewery_type="planning"),
                               self._b(state_province="Indiana"),
                               self._b(latitude=41.5, longitude=-81.7)],  # Cleveland: outside the ring ledger
                              ledger, towns)
        self.assertEqual([(e["name"], e["city"], e["category"]) for e in got],
                         [("Loose Rail Brewing", "Canal Winchester", "Brewery")])
        self.assertEqual(got[0]["email"], "")

    def test_bucket_town_and_no_point_rows(self):
        import h3
        cell = h3.latlng_to_cell(39.46, -82.23, 7)
        ledger, towns = {cell: "Rest of Hocking County"}, {"Pickerington"}
        got = cl.obdb_entries([self._b(city="Nelsonville", latitude=39.46, longitude=-82.23),
                               self._b(name="Combustion Brewery", city="Pickerington", postal_code="43147-1484",
                                       latitude=None, longitude=None),
                               self._b(name="Southside", city="Cambridge", postal_code="43725",
                                       latitude=None, longitude=None)], ledger, towns)
        self.assertEqual([(e["name"], e["city"]) for e in got],
                         [("Loose Rail Brewing", "Rest of Hocking County"), ("Combustion Brewery", "Pickerington")])


class FillOnlyMerge(unittest.TestCase):
    def test_fill_only_adds_nothing_and_never_copies_a_shared_site(self):
        import csv
        import json
        import tempfile
        from unittest import mock
        fields = ["name", "email", "instagram", "website", "contact_form_url", "phone", "address", "city",
                  "category", "source", "verified_date", "facebook", "other_emails", "form_status", "lat", "lon"]
        base = {f: "" for f in fields}
        rows = [dict(base, name="North High Brewing Co.", address="1125 Cleveland Ave", city="Columbus"),
                dict(base, name="North High Brewing", address="250 S State St", city="Westerville",
                     website="northhighbrewing.com"),
                dict(base, name="Staas Brewing Company", address="31 W Winter St", city="Delaware")]
        entries = [{"name": "North High Brewing", "website": "http://www.northhighbrewing.com", "phone": "",
                    "address": "1125 Cleveland Ave", "city": "Columbus", "source": "s1"},
                   {"name": "Staas Brewing Company", "website": "http://www.staasbrewing.com", "phone": "",
                    "address": "31 W Winter St", "city": "Delaware", "source": "s2"},
                   {"name": "Platform Beer Co Taproom", "website": "http://www.platformbeer.co", "phone": "",
                    "address": "408 N 6th St", "city": "Columbus", "source": "s3"}]
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "lists"))
            json.dump(entries, open(os.path.join(d, "lists", "obdb.json"), "w"))
            mp = os.path.join(d, "columbus_claude_master.csv")
            with open(mp, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)
            with mock.patch.object(cl, "OUT", d), mock.patch.object(cl, "LISTS", os.path.join(d, "lists")), \
                    mock.patch.object(cl, "CACHE", d), mock.patch("builtins.print"):
                cl.merge(["obdb"])
            got = list(csv.DictReader(open(mp, newline="")))
        self.assertEqual(len(got), 3)  # Platform (unmatched) is not added
        self.assertEqual(got[0]["website"], "")  # the chain's root site is on the Westerville row already
        self.assertEqual(got[2]["website"], "http://www.staasbrewing.com")  # a lone site fills the blank
