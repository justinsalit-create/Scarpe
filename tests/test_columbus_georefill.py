import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import columbus_georefill as gr  # noqa: E402


class MX:
    def check(self, *_):
        return "valid"

    def ok(self, *_):
        return True


def row(**k):
    r = {"name": "", "email": "", "other_emails": "", "website": "", "phone": "", "address": "", "city": "",
         "lat": "", "lon": "", "instagram": "", "facebook": "", "form_status": "", "contact_form_url": "",
         "source": "s"}
    r.update(k)
    return r


def clus(**k):
    c = {"name": "", "city": "", "address": "", "lat": 0.0, "lon": 0.0, "website": "", "emails": [], "phone": "",
         "facebook": "", "instagram": "", "brand": "", "srcs": ["overture"], "recs": [], "closed_overture": False,
         "open_other": False}
    c.update(k)
    return c


class Guards(unittest.TestCase):
    def test_other_towns_root_site_refused_branch_page_kept(self):
        towns = {"theclubhousecolumbus.com": {"Columbus", "Mansfield"}, "duckdonuts.com": {"Dublin", "Pickerington"},
                 "dochendersonsrestaurant.com": {"Marysville"}}
        self.assertFalse(gr.website_ok(row(city="Mansfield"), "http://theclubhousecolumbus.com/", towns))
        self.assertTrue(gr.website_ok(row(city="Pickerington"), "https://www.duckdonuts.com/pickerington", towns))
        self.assertTrue(gr.website_ok(row(city="Marysville"), "http://www.dochendersonsrestaurant.com", towns))

    def test_group_mailbox_on_another_row_refused(self):
        other = row(name="Creno's Pizza", city="Lancaster", email="marketing@crenospizzaco.com")
        me = row(name="Creno's Quickfire Pizza", city="Newark")
        by = {"marketing@crenospizzaco.com": [other]}
        self.assertFalse(gr.email_ok(me, "marketing@crenospizzaco.com", {}, by))

    def test_chain_domain_email_needs_branch_in_local_part(self):
        towns = {"raxroastbeef.com": {"Lancaster", "Circleville"}, "sunnystreetcafe.com": {"Grove City", "Columbus"}}
        rax = row(name="Rax", city="Circleville", address="24585 US Highway 23 S")
        self.assertTrue(gr.email_ok(rax, "circleville.oh@raxroastbeef.com", towns, {}))
        self.assertFalse(gr.email_ok(row(name="Sunny Street Cafe", city="Columbus"), "info@sunnystreetcafe.com",
                                     towns, {}))

    def test_free_mail_is_not_a_chain_domain(self):
        towns = {"gmail.com": {"Columbus", "Newark", "Delaware"}}
        self.assertTrue(gr.email_ok(row(name="Stadz Pizzeria", city="Rest of Franklin County"),
                                    "stadzpizzeria@gmail.com", towns, {}))


class Refill(unittest.TestCase):
    def test_fills_only_rows_without_email_never_overwrites_and_never_adds(self):
        rows = [row(name="Main Bar Demo", city="Columbus", address="16 West Main Street", lat="39.9562",
                    lon="-83.0001", phone="(614) 228-3129", facebook="https://www.facebook.com/mainbardemo"),
                row(name="Has Mail Cafe", city="Columbus", address="100 High St", lat="39.99", lon="-83.0",
                    phone="(614) 555-0100", email="hi@hasmailcafe.com")]
        cls = [clus(name="Main Bar Demo", city="Columbus", address="16 W Main St", lat=39.9562, lon=-83.0001,
                    phone="+16142283129", emails=["mainbardemo@gmail.com"], facebook="https://www.facebook.com/x1"),
               clus(name="Has Mail Cafe", city="Columbus", address="100 High St", lat=39.99, lon=-83.0,
                    phone="+16145550100", emails=["other@hasmailcafe.com"], instagram="https://instagram.com/hmc"),
               clus(name="Brand New Place", city="Columbus", lat=39.90, lon=-83.1, srcs=["osm", "overture"])]
        st, samples = gr.refill(rows, cls, MX())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["email"], "mainbardemo@gmail.com")
        self.assertEqual(rows[0]["facebook"], "https://www.facebook.com/mainbardemo")
        self.assertEqual(rows[1]["email"], "hi@hasmailcafe.com")
        self.assertEqual(rows[1]["instagram"], "")
        self.assertEqual(st["email"], 1)
        self.assertEqual(samples[0]["lane"], "facebook->email")

    def test_closed_in_overture_alone_is_not_used(self):
        rows = [row(name="Closed Demo Diner", city="Columbus", lat="39.95", lon="-83.0", phone="(614) 555-0199")]
        cls = [clus(name="Closed Demo Diner", city="Columbus", lat=39.95, lon=-83.0, phone="+16145550199",
                    emails=["closeddemodiner@gmail.com"], closed_overture=True)]
        gr.refill(rows, cls, MX())
        self.assertEqual(rows[0]["email"], "")


if __name__ == "__main__":
    unittest.main()
