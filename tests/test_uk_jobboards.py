import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import uk_jobboards as j  # noqa: E402


class EscapeTheCityTest(unittest.TestCase):
    XML = ("<urlset><url><loc>https://www.escapethecity.org/opportunity/64709-social-media-manager-at-jubel-beer</loc></url>"
           "<url><loc>https://www.escapethecity.org/opportunity/64602-customer-solutions-team-leader-at-so-energy</loc></url>"
           "<url><loc>https://www.escapethecity.org/opportunity/64330-brand-manager-at-oatly</loc></url>"
           "<url><loc>https://www.escapethecity.org/opportunity/64330-brand-manager-at-oatly</loc></url>"
           "<url><loc>https://www.escapethecity.org/organisation/oatly</loc></url></urlset>")
    PAGE = ('<h1 class="hero__title">Social Media &amp; Content Manager</h1> <h2 class="hero__org">Jubel Beer</h2>'
            '<block-x payload="{&quot;row-label&quot;:&quot;Location&quot;,&quot;show&quot;:true,&quot;icon&quot;:'
            '&quot;https://x/pin.svg&quot;,&quot;tick&quot;:false,&quot;short-text&quot;:&quot;London, United Kingdom'
            '&quot;,&quot;longer-text&quot;:null}"></block-x>'
            '<div class="company__info"> <a href="https://www.jubelbeer.com" rel="nofollow" target="_blank"></a></div>')

    def test_sitemap_marketing_roles_only(self):
        got = j.opportunities(self.XML)
        self.assertEqual([(t, o) for _u, t, o in got], [("social media manager", "jubel-beer"), ("brand manager", "oatly")])

    def test_parse_job_page(self):
        job = j.parse_job(self.PAGE)
        self.assertEqual(job, {"title": "Social Media & Content Manager", "name": "Jubel Beer",
                               "website": "https://www.jubelbeer.com", "location": "London, United Kingdom"})
        self.assertTrue(j.keep(job))

    def test_keep_rules(self):
        base = {"title": "Brand Manager", "name": "Oatly", "website": "http://oatly.com", "location": ""}
        self.assertTrue(j.keep(base))  # no country given: the site check decides
        self.assertFalse(j.keep(dict(base, location="United States, US")))
        self.assertFalse(j.keep(dict(base, location="Hamburg, Germany")))
        self.assertFalse(j.keep(dict(base, location="Austin TX")))
        self.assertTrue(j.keep(dict(base, location="Hybrid - Linked to Ewell (Surrey)")))
        self.assertTrue(j.keep(dict(base, location="GBR Wentworth Office")))
        self.assertTrue(j.keep(dict(base, location="Harwell, United Kingdom, or Noordwijk, Netherlands")))
        self.assertFalse(j.keep(dict(base, website="https://www.linkedin.com/company/oatly")))
        self.assertFalse(j.keep(dict(base, website="https://boards.greenhouse.io/oatly")))
        self.assertFalse(j.keep(dict(base, website="")))
        self.assertFalse(j.keep(dict(base, name="Climate Action", website="https://www.climateaction.org")))
        self.assertFalse(j.keep(dict(base, name="Lancashire Wildlife Trust", website="http://lancswt.org.uk")))


if __name__ == "__main__":
    unittest.main()
