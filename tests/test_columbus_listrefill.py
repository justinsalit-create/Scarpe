import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import columbus_listrefill as lr  # noqa: E402


class MX:
    def check(self, *_):
        return "valid"


def row(**k):
    r = {"name": "", "email": "", "other_emails": "", "website": "", "phone": "", "address": "", "city": "",
         "lat": "", "lon": "", "instagram": "", "facebook": "", "form_status": "", "contact_form_url": "",
         "source": "s"}
    r.update(k)
    return r


def ent(**k):
    e = {"name": "", "city": "", "address": "", "phone": "", "website": "", "email": "", "instagram": "",
         "facebook": "", "src": "yp_test.json"}
    e.update(k)
    return e


class Sites(dict):
    def get(self, url):
        import columbus_sweep as cs
        return dict.get(self, cs.SiteCache.key(url))


class Match(unittest.TestCase):
    def test_same_street_matches_across_town_labels(self):
        r = row(name="Wholly Joe's", city="Rest of Delaware County", address="1182 E Powell Rd")
        self.assertTrue(lr.same_venue(ent(name="Wholly Joes", city="Lewis Center", address="1182 E Powell Rd"),
                                      r, {}))

    def test_two_house_numbers_are_two_branches(self):
        r = row(name="Donatos Pizza", city="Hilliard", address="3817 Main St", phone="(614) 529-7200")
        e = ent(name="Donatos Pizza", city="Hilliard", address="1730 Hilliard Rome Rd", phone="(614) 529-7200")
        self.assertFalse(lr.same_venue(e, r, {"6145297200": 1}))

    def test_shared_phone_line_needs_one_master_row(self):
        r = row(name="Family Affair Cafe", city="Columbus", phone="(614) 322-0222")
        e = ent(name="Family Affair Cafe", city="Groveport", address="3781 S Hamilton Rd", phone="(614) 322-0222")
        self.assertTrue(lr.same_venue(e, r, {"6143220222": 1}))
        self.assertFalse(lr.same_venue(e, r, {"6143220222": 2}))

    def test_name_only_is_not_enough(self):
        r = row(name="Texas Roadhouse", city="Grove City")
        self.assertFalse(lr.same_venue(ent(name="Texas Roadhouse", city="Grove City",
                                           address="4155 Parkway Centre Dr"), r, {}))

    def test_other_business_on_the_line_refused(self):
        r = row(name="Mama Jones Bar & Grill", city="Washington Court House", address="618 Rose Ave")
        self.assertFalse(lr.same_venue(ent(name="Demented Bar and Grill", address="618 Rose Ave"), r, {}))


class Fields(unittest.TestCase):
    def test_directory_pages_and_refused_sites_not_taken(self):
        r = row(name="Mike's Grill", city="Columbus")
        self.assertEqual(lr.entry_site(ent(website="https://mikes-grill.menu-world.com/"), r, {}), ("", ""))
        self.assertEqual(lr.entry_site(ent(website="http://dragoninnoh.localsearch.com"),
                                       row(name="Dragon Inn"), {}), ("", ""))
        self.assertEqual(lr.entry_site(ent(website="http://www.villagetavern.com"),
                                       row(name="Village Tavern", city="Kirkersville"), {}), ("", ""))

    def test_yellowpages_facebook_link_fills_facebook(self):
        kind, v = lr.entry_site(ent(website="http://www.facebook.com/TrabueTavern"), row(name="Trabue Tavern"), {})
        self.assertEqual(kind, "facebook")
        self.assertIn("TrabueTavern", v)

    def test_social_handles(self):
        self.assertFalse(lr.social_ok("https://www.facebook.com/pg", row(name="Bob's Pizza House"), False))
        self.assertFalse(lr.social_ok("https://www.facebook.com/alleydogs", row(name="Lotus Grill"), False))
        self.assertTrue(lr.social_ok("https://www.facebook.com/136737486468872", row(name="Big Tony's"), False))
        self.assertTrue(lr.social_ok("https://www.facebook.com/Twins-Tavern-120884221259177",
                                     row(name="Twin's Tavern"), False))
        # a chain branch: only a handle naming the branch's town or street
        self.assertTrue(lr.social_ok("https://www.instagram.com/cfalancasteroh/",
                                     row(name="Chick-fil-A", city="Lancaster"), True))
        self.assertFalse(lr.social_ok("https://www.instagram.com/themeltingpotrestaurants/",
                                      row(name="The Melting Pot", city="Columbus"), True))
        self.assertFalse(lr.social_ok("https://www.instagram.com/bareburger/", row(name="Bareburger"), False))


class Refill(unittest.TestCase):
    def test_fills_website_and_cached_crawl_email(self):
        r = row(name="Fat Cat Pizza", city="Lancaster", address="1415 Sheridan Dr", phone="(740) 652-9240",
                facebook="https://www.facebook.com/fatcat")
        es = [ent(name="Fat Cat Pizza", city="Lancaster", address="1415 Sheridan Dr", phone="(740) 652-9240",
                  website="https://fatcatpizzas.com")]
        sites = Sites({"fatcatpizzas.com": {"status": "ok", "emails": ["orders@fatcatpizzas.com"],
                                            "instagram": ["https://www.instagram.com/fatcatpizzalancaster/"]}})
        st, samples = lr.refill([r], es, MX(), sites)
        self.assertEqual(r["website"], "https://fatcatpizzas.com")
        self.assertEqual(r["email"], "orders@fatcatpizzas.com")
        self.assertEqual(st["lane_moves"], 1)

    def test_never_overwrites_and_skips_rows_with_email(self):
        r = row(name="Lievita", city="Chillicothe", address="85 N Paint St", email="hi@lievita.com",
                website="https://old.example")
        st, samples = lr.refill([r], [ent(name="Lievita", address="85 N Paint St",
                                          website="https://eatlievita.com")], MX(), Sites())
        self.assertEqual(r["website"], "https://old.example")
        self.assertEqual(samples, [])

    def test_two_sites_for_one_venue_take_none(self):
        r = row(name="Eastern Wok", city="Columbus", address="3877 S High St")
        es = [ent(name="Eastern Wok", address="3877 S High St", website="http://www.eastern-wok.com"),
              ent(name="Eastern Wok", address="3877 S High St", website="http://www.easternwokcolumbus.com")]
        st, _ = lr.refill([r], es, MX(), Sites())
        self.assertEqual(r["website"], "")
        self.assertEqual(st["site_conflict"], 1)

    def test_chain_shared_root_site_not_copied_to_another_branch(self):
        high = row(name="Bareburger", city="Columbus", address="463 North High Street",
                   website="https://www.bareburger.com")
        easton = row(name="Bareburger", city="Columbus", address="4206 Worth Ave")
        lr.refill([high, easton], [ent(name="Bareburger", address="4206 Worth Avenue",
                                       website="https://bareburger.com/")], MX(), Sites())
        self.assertEqual(easton["website"], "")
        kfc = row(name="Kfc", city="Columbus", address="3721 Fishinger Blvd")
        other = row(name="KFC", city="Columbus", address="100 Main St", website="https://locations.kfc.com/oh/x")
        lr.refill([other, kfc], [ent(name="KFC", address="3721 Fishinger Blvd",
                                     website="https://locations.kfc.com/oh/hilliard/3721-fishinger-blvd")],
                  MX(), Sites())
        self.assertIn("3721-fishinger-blvd", kfc["website"])  # a branch page is this branch's own

    def test_group_mailbox_on_another_row_refused(self):
        other = row(name="Jolene's Books", city="Granville", email="jolenesbookstore@gmail.com")
        r = row(name="Jolene's", city="Newark", address="5 South 3rd Street")
        lr.refill([other, r], [ent(name="Jolene's", address="5 South 3rd Street",
                                   email="jolenesbookstore@gmail.com")], MX(), Sites())
        self.assertEqual(r["email"], "")


if __name__ == "__main__":
    unittest.main()
