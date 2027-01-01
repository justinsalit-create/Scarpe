import csv
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import uk_brands as ub  # noqa: E402
import uk_fhrs  # noqa: E402


def row(brand, site, email, category="Speciality food"):
    return {"brand": brand, "website": site, "email": email, "other_emails": "", "category": category, "city": "",
            "region": "", "country": "UK", "postcode": "", "phone": "", "source_url": site, "found_via": "test",
            "mx": "ok", "verified_date": "2027-01-01"}


class WriteRoundParkingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        out = self.tmp.name
        self.patches = [mock.patch.object(ub, "OUT", out),
                        mock.patch.object(ub, "NONFOOD_DIR", os.path.join(out, "nonfood_separate")),
                        mock.patch.object(ub, "status", lambda: None),
                        mock.patch.object(ub, "git_commit", mock.Mock()),
                        mock.patch.object(ub, "log", lambda *a, **k: None)]
        for p in self.patches:
            p.start()
        with open(os.path.join(out, "uk_brands_round07.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=ub.FIELDS)
            w.writeheader()
            w.writerow(row("Old Bakery", "https://oldbakery.co.uk/", "hello@oldbakery.co.uk"))

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def read(self, *parts):
        with open(os.path.join(self.tmp.name, *parts)) as f:
            return list(csv.DictReader(f))

    def test_nonfood_parked_not_dropped(self):
        ub.write_round([row("Honey Bee Farm", "https://honeybeefarm.co.uk/", "shop@honeybeefarm.co.uk"),
                        row("Home County Candle Co", "https://homecountycandle.com/", "info@homecountycandle.com"),
                        row("Old Bakery", "https://oldbakery.co.uk/", "hello@oldbakery.co.uk")])
        food = self.read("uk_brands_round08.csv")
        self.assertEqual([r["brand"] for r in food], ["Honey Bee Farm"])
        parked = self.read("nonfood_separate", "uk_nonfood_round08.csv")
        self.assertEqual([r["email"] for r in parked], ["info@homecountycandle.com"])

    def test_nonfood_only_batch_still_parked(self):
        ub.write_round([row("Home County Candle Co", "https://homecountycandle.com/", "info@homecountycandle.com")])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "uk_brands_round08.csv")))
        self.assertEqual(len(self.read("nonfood_separate", "uk_nonfood_round08.csv")), 1)
        # a second batch for the same round number appends, and a parked row is never parked twice
        ub.write_round([row("Home County Candle Co", "https://homecountycandle.com/", "info@homecountycandle.com"),
                        row("Wax Works Studio", "https://waxworksstudio.co.uk/", "hi@waxworksstudio.co.uk")])
        self.assertEqual([r["brand"] for r in self.read("nonfood_separate", "uk_nonfood_round08.csv")],
                         ["Home County Candle Co", "Wax Works Studio"])


class NoCommitTest(unittest.TestCase):
    def test_env_skips_git(self):
        with mock.patch.dict(os.environ, {"UK_NO_COMMIT": "1"}), mock.patch.object(ub.subprocess, "run") as run, \
                mock.patch.object(ub, "log", lambda *a, **k: None):
            ub.git_commit("msg")
        run.assert_not_called()


class ChnewSnapshotTest(unittest.TestCase):
    PAGE = ('<a href="BasicCompanyData-2027-01-01-part1_7.zip">x</a>'
            '<a href="BasicCompanyData-2027-01-01-part7_7.zip">x</a>'
            '<a href="BasicCompanyData-2026-12-01-part1_7.zip">old</a>')

    def test_newest_snapshot(self):
        self.assertEqual(uk_fhrs.snapshot_date(self.PAGE), "2027-01-01")
        self.assertEqual(uk_fhrs.snapshot_date("<html>maintenance</html>"), "")

    def test_list_keyed_by_snapshot(self):
        self.assertTrue(uk_fhrs.chnew_path("2027-01-01").endswith("chnew_2027-01-01.json"))
        self.assertEqual(uk_fhrs.chnew_path(""), uk_fhrs.CHNEW_LIST)


if __name__ == "__main__":
    unittest.main()
