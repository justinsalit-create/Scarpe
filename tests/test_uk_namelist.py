import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import uk_namelist as n  # noqa: E402


class CotswoldFayreTest(unittest.TestCase):
    NEW = ('<div class="collection-card"><a\n    href="/collections/baboo-gelato"\n    '
           'class="collection-card__wrapper relative flex">\n<div><img src="//x/Baboo-Gelato-Logo.png" alt="Baboo Gelato"'
           ' srcset="x"></div></a></div>')
    AZ = ('<a href="/collections/aagrah">Aagrah</a><a href="/collections/annas">Anna&#39;s</a>'
          '<a href="/collections/baboo-gelato">Baboo Gelato</a><a href="/collections/adios-plastic">Adios Plastic</a>'
          '<a href="/collections/who-gives-a-crap">Who Gives A Crap</a>'
          '<a href="/collections/dewkes-snacks-for-dogs">Dewkes Snacks for Dogs</a>'
          '<a href="/collections/the-cheeky-panda">The Cheeky Panda</a>')

    def test_names_from_both_pages(self):
        got = n.cotswold_fayre_names([("https://cf/pages/new-brands", self.NEW), ("https://cf/pages/brands", self.AZ)])
        names = [e["name"] for e in got]
        self.assertEqual(names, ["Baboo Gelato", "Aagrah", "Anna's"])
        self.assertEqual(got[0]["src"], "https://cf/pages/new-brands")  # a new brand keeps the New Brands page

    def test_non_food_left_out(self):
        got = {e["name"] for e in n.cotswold_fayre_names([("u", self.AZ)])}
        for bad in ("Adios Plastic", "Who Gives A Crap", "Dewkes Snacks for Dogs", "The Cheeky Panda"):
            self.assertNotIn(bad, got)

    def test_range_venue_guard(self):
        self.assertTrue(n.RANGE_VENUE.search("Café | Café, The Miller's Kitchen, Kersey"))
        self.assertTrue(n.RANGE_VENUE.search("Delicious wood-fired seasonal food and changing menus at Loddon Brewery"))
        self.assertFalse(n.RANGE_VENUE.search("EAGER Extra ordinary, extremely online juice. Drinks delivered direct"))
        self.assertIn("cotswold_fayre", n.RANGE_SOURCES)
        self.assertNotIn("wba", n.RANGE_SOURCES)  # bread award winners are often bakery cafes

    def test_registered(self):
        self.assertIn("cotswold_fayre", n.SOURCES)


class EpicuriumTest(unittest.TestCase):
    XML = ('<urlset><url><loc>https://www.epicurium.co.uk/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/raging-bull-biltong/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/the-savourists-2/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/booja-booja/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/our-brands/orange-county-cbd/</loc></url>'
           '<url><loc>https://www.epicurium.co.uk/categories/wholesale-crisps-and-snacks/</loc></url></urlset>')

    def test_names(self):
        got = n.epicurium_names(self.XML)
        self.assertEqual([e["name"] for e in got], ["Raging Bull Biltong", "The Savourists"])
        self.assertEqual(got[1]["src"], "https://www.epicurium.co.uk/our-brands/the-savourists-2/")
        self.assertEqual(got[1]["slug"], "ep-the-savourists")

    def test_registered(self):
        self.assertIn("epicurium", n.SOURCES)
        self.assertIn("epicurium", n.RANGE_SOURCES)


class GreencityTest(unittest.TestCase):
    PAGE = ('<a href="https://www.greencity.coop/brand/allinson-s" title="Allinson&#039;s">'
            '<a href="https://www.greencity.coop/brand/artisan-%26-co" title="Artisan &amp; Co">'
            '<a href="https://www.greencity.coop/brand/ecover" title="Ecover">'
            '<a href="https://www.greencity.coop/brand/suma" title="Suma">'
            '<a href="https://www.greencity.coop/brand/booja-booja" title="Booja Booja">'
            '<a href="https://www.greencity.coop/brand/vegware" title="Vegware">'
            '<a href="https://www.greencity.coop/brand/allinson-s" title="Allinson&#039;s">')

    def test_names(self):
        got = n.greencity_names(self.PAGE)
        self.assertEqual([e["name"] for e in got], ["Allinson's", "Artisan & Co"])
        self.assertEqual(got[1]["src"], "https://www.greencity.coop/brand/artisan-%26-co")
        self.assertEqual(got[1]["slug"], "gc-artisan-co")

    def test_food_brands_kept(self):
        page = '<a href="https://www.greencity.coop/brand/suma-x" title="Sumac Co">'
        self.assertEqual([e["name"] for e in n.greencity_names(page)], ["Sumac Co"])

    def test_software_namesake_not_food(self):
        self.assertTrue(n.NAME_NOT_FOOD.search("The UK's Leading MES Systems Provider | Hellenic Systems"))
        self.assertFalse(n.NAME_NOT_FOOD.search("Hellenic Foods | Greek olives, feta and filo"))

    def test_registered(self):
        self.assertIn("greencity", n.SOURCES)
        self.assertIn("greencity", n.RANGE_SOURCES)


class InfinityTest(unittest.TestCase):
    CSV = ("\ufeffProduct code,product description,brand,concatprodsize as text\n"
           "1,Arborio Rice,Infinity Foods,6x500g\n"
           "2,Miso Paste,Clearspring,6x300g\n"
           "3,Nori Sheets,Clearspring,6x25g\n"
           "4,Laundry Liquid,Bio-D,6x1l\n"
           "5,Vitamin D Spray,BetterYou,6x15ml\n"
           "6,Chocolate Bar,Booja Booja,12x35g\n"
           "7,Tahini,Bold Bean Co,6x200g\n")
    XML = ("<urlset><url><loc>https://www.infinityfoodswholesale.coop/world-foods/miso/miso-paste-clearspring-6x300g</loc></url>"
           "<url><loc>https://www.infinityfoodswholesale.coop/household-and-non-food/household-cleaning-products/"
           "laundry-liquid-bio-d-6x1l</loc></url>"
           "<url><loc>https://www.infinityfoodswholesale.coop/food-cupboard/supplements/vitamin-d-spray-betteryou-6x15ml</loc></url>"
           "<url><loc>https://www.infinityfoodswholesale.coop/food-cupboard/snack-bars/home</loc></url></urlset>")

    def test_names(self):
        got = n.infinity_names(self.CSV, self.XML)
        # the wholesaler's own brand, household brands, supplement brands and excluded brands are left out;
        # a brand with no sitemap product (Bold Bean Co) is kept for the food check
        self.assertEqual([e["name"] for e in got], ["Clearspring", "Bold Bean Co"])
        self.assertEqual(got[0]["slug"], "if-clearspring")

    def test_registered(self):
        self.assertIn("infinity", n.SOURCES)
        self.assertIn("infinity", n.RANGE_SOURCES)


class NaturalGroceryTest(unittest.TestCase):
    FOOD = ('<h1 class="page-title">Cotswold Fudge Co.</h1><li class="product type-product product_cat-grocery '
            'product_cat-sweets product_cat-whats-new">')
    CARDS = '<h1>Art Eco Designs</h1><li class="product product_cat-greeting-cards product_cat-household">'

    def test_food_brand_kept_and_new_flagged(self):
        e = n.naturalgrocery_brand("https://www.naturalgrocery.co.uk/brand/cotswold-fudge-co/", self.FOOD)
        self.assertEqual(e["name"], "Cotswold Fudge Co")
        self.assertEqual(e["slug"], "ng-cotswold-fudge-co")
        self.assertTrue(e["new"])

    def test_non_food_and_excluded_left_out(self):
        self.assertIsNone(n.naturalgrocery_brand("https://x/brand/art-eco-designs/", self.CARDS))
        self.assertIsNone(n.naturalgrocery_brand("https://x/brand/booja-booja/",
                                                 '<h1>Booja Booja</h1><li class="product_cat-grocery">'))

    def test_registered(self):
        self.assertIn("naturalgrocery", n.SOURCES)
        self.assertIn("naturalgrocery", n.RANGE_SOURCES)


class SousChefTest(unittest.TestCase):
    NEW = ('[{"id":1,"gid":"gid:\\/\\/shopify\\/Product\\/1","vendor":"Quail Ceramics","type":"Tableware","handle":"a"},'
           '{"id":2,"vendor":"Bret\'s Crisps","type":"Ingredients","handle":"b"},'
           '{"id":3,"vendor":"Booja Booja","type":"Ingredients","handle":"c"}]')
    ING = ('[{"id":4,"vendor":"Sous Chef","type":"Ingredients"},{"id":5,"vendor":"Poon\\u0026#39;s","type":"Ingredients"},'
           '{"id":6,"vendor":"Bret\'s Crisps","type":"Ingredients"},{"id":7,"vendor":"The Chef\'s Press","type":"Cookware"},'
           '{"id":8,"vendor":"Halen M\\u00f4n","type":"Ingredients"}]')

    def test_vendors_decoded(self):
        self.assertIn(("Halen M\u00f4n", "Ingredients"), n.souschef_vendors(self.ING))
        self.assertIn(("Poon's", "Ingredients"), n.souschef_vendors(self.ING))

    def test_food_vendors_only_new_first(self):
        got = n.souschef_names([(self.NEW, n.SC + "/collections/new-arrivals"),
                                (self.ING, n.SC + "/collections/ingredients?page=2")])
        self.assertEqual([e["name"] for e in got], ["Bret's Crisps", "Poon's", "Halen M\u00f4n"])
        self.assertTrue(got[0]["new"])
        self.assertFalse(got[1]["new"])
        self.assertEqual(got[0]["slug"], "sc-bret-s-crisps")

    def test_bare_title_venue_caught_from_text(self):
        cafe = ("<title>Home | Rizzoli</title><body><nav>Home Our Food Menus</nav><p>Welcome to Caff&egrave; Rizzoli. "
                "A Prosecco Bar and Caffe that draws from Italian culture.</p></body>")
        rest = "<title>Mangal Kitchen</title><body>Home Online Ordering BOOK A TABLE Modern Turkish Cuisine</body>"
        brand = "<title>Wilderbee</title><body>The UK's original hot honey. Shop now. Stockists and trade.</body>"
        self.assertTrue(n.range_venue("Home | Rizzoli", cafe))
        self.assertTrue(n.range_venue("Mangal Kitchen", rest))
        self.assertFalse(n.range_venue("Wilderbee", brand))

    def test_registered(self):
        self.assertIn("souschef", n.SOURCES)
        self.assertIn("souschef", n.RANGE_SOURCES)


class AbelAndColeTest(unittest.TestCase):
    # category pages carry product data inside an escaped JSON string (Next.js flight data)
    NEW = ('self.__next_f.push([1,"{\\"productName\\":\\"Crisps\\",\\"productBrand\\":\\"Pip \\u0026 Nut\\",'
           '\\"productType\\":1},{\\"productBrand\\":\\"Abel \\u0026 Cole\\"},{\\"productBrand\\":\\"This week: Classic '
           'Beef \\u0026 Mushroom Pie\\"},{\\"productBrand\\":\\"Booja-Booja\\"}"])')
    PANTRY = ('{\\"productBrand\\":\\"Jasper\\u2019s Organic Treasures\\"},{\\"productBrand\\":\\"Pip \\u0026 Nut\\"},'
              '{\\"productBrand\\":\\"Who Gives a Crap\\"},{\\"productBrand\\":\\"Halloumi, Chickpea \\u0026 Coconut '
              'Curry\\"},{\\"productBrand\\":\\"Authentic Bread Co.\\"}')
    PRODUCERS = ('<a href="/producer/343/hodmedods"><div class="brand-name">Hodmedods</div></a>'
                 '<a href="/producer/48/vrai"><section><h2>Vrai</h2></section></a>'
                 '<a href="/producer/313/loofco"><div class="brand-name">Loofco</div></a>'
                 '<a href="/producer/18/x"><div class="brand-name">Helen Browning&#39;s Organic</div></a>')

    def test_brands_decoded(self):
        self.assertEqual(n.ac_brands(self.PANTRY)[:2], ["Jasper\u2019s Organic Treasures", "Pip & Nut"])

    def test_food_brands_only_new_first(self):
        got = n.abelandcole_names([(self.NEW, n.AC + "/new/new"), (self.PANTRY, n.AC + "/pantry")], self.PRODUCERS)
        self.assertEqual([e["name"] for e in got], ["Pip & Nut", "Jasper's Organic Treasures", "Authentic Bread Co",
                                                    "Hodmedods", "Helen Browning's Organic", "Vrai"])
        self.assertTrue(got[0]["new"])
        self.assertFalse(got[1]["new"])
        self.assertEqual(got[0]["slug"], "ac-pip-nut")
        self.assertEqual(got[3]["src"], n.AC + "/producers")

    def test_food_pages_only(self):
        self.assertFalse([p for p in n.AC_PAGES if any(w in p for w in ("household", "flowers", "supplements", "offers"))])

    def test_registered(self):
        self.assertIn("abelandcole", n.SOURCES)
        self.assertIn("abelandcole", n.RANGE_SOURCES)


class NorfolkDeliTest(unittest.TestCase):
    PAGE = ('[{"id":1,"vendor":"The Norfolk Deli","type":"Hampers"},{"id":2,"vendor":"Ampersand Brewery","type":"Beer"},'
            '{"id":3,"vendor":"Walsingham Candles","type":"Candle"},{"id":4,"vendor":"Leighs Bees","type":"Honey"},'
            '{"id":5,"vendor":"Ampersand Brewery","type":"Beer"},{"id":6,"vendor":"Crush Foods","type":"Hamper items"},'
            '{"id":7,"vendor":"Mrs Temple\\u2019s","type":"Cheese"},{"id":8,"vendor":"Booja Booja","type":"Chocolate"}]')

    def test_food_vendors_once(self):
        got = n.norfolkdeli_names([(self.PAGE, n.ND + "/collections/all?page=3")])
        self.assertEqual([e["name"] for e in got], ["Ampersand Brewery", "Leighs Bees", "Mrs Temple's"])
        self.assertEqual(got[0]["slug"], "nd-ampersand-brewery")
        self.assertEqual(got[0]["src"], n.ND + "/collections/all?page=3")

    def test_registered(self):
        self.assertIn("norfolkdeli", n.SOURCES)
        self.assertIn("norfolkdeli", n.RANGE_SOURCES)


class CheeseShopsTest(unittest.TestCase):
    PAGE = ('[{"id":1,"vendor":"The Cheese Society","type":"Cheese Gift Boxes"},{"id":2,"vendor":"Fen Farm Dairy",'
            '"type":"Cheese"},{"id":3,"vendor":"CambridgeCheeseCo","type":"Chutney"},{"id":4,"vendor":"The Cambridge '
            'Cheese Company","type":"Gift Card"},{"id":5,"vendor":"Fen Farm Dairy","type":"Cheese"},{"id":6,'
            '"vendor":"Neal\u2019s Yard Creamery","type":"Cheese"},{"id":7,"vendor":"Booja Booja","type":"Chocolate"},'
            '{"id":8,"vendor":"Godminster","type":""},{"id":9,"vendor":"Belazu","type":"Olives"}]')

    def test_food_vendors_once(self):
        got = n.cheeseshops_names([(self.PAGE, n.CHEESE_SHOPS[1] + "/collections/all?page=2")])
        self.assertEqual([e["name"] for e in got], ["Fen Farm Dairy", "Neal's Yard Creamery", "Belazu"])
        self.assertEqual(got[0]["slug"], "cs-fen-farm-dairy")
        self.assertEqual(got[0]["src"], n.CHEESE_SHOPS[1] + "/collections/all?page=2")

    def test_both_shops_keyed_on_vendor(self):
        a = ('{"vendor":"Fen Farm Dairy","type":"Cheese"}', n.CHEESE_SHOPS[0] + "/collections/all")
        b = ('{"vendor":"Fen Farm Dairy","type":"Cheese"}', n.CHEESE_SHOPS[1] + "/collections/all")
        self.assertEqual(len(n.cheeseshops_names([a, b])), 1)

    def test_registered(self):
        self.assertIn("cheeseshops", n.SOURCES)
        self.assertIn("cheeseshops", n.RANGE_SOURCES)


class DelisTest(unittest.TestCase):
    PAGE = ('[{"id":1,"vendor":"The Fine Cheese Co.","type":"Crackers"},{"id":2,"vendor":"Baron Bigod",'
            '"type":"Cheese"},{"id":3,"vendor":"Partridges","type":"Hampers"},{"id":4,"vendor":"Opinel",'
            '"type":"Cheese Knife"},{"id":5,"vendor":"Baron Bigod","type":"Cheese"},{"id":6,'
            '"vendor":"Pump Street Chocolate","type":"Chocolate"},{"id":7,"vendor":"Love Cocoa","type":"Chocolate"},'
            '{"id":8,"vendor":"Brand","type":"Tea"},{"id":9,"vendor":"Riedel","type":"Glassware"},'
            '{"id":10,"vendor":"Tregothnan","type":""},{"id":11,"vendor":"Hawkshead Relish","type":"Chutney"}]')

    def test_food_vendors_once(self):
        got = n.delis_names([(self.PAGE, n.DELIS[0] + "/collections/all?page=4")])
        self.assertEqual([e["name"] for e in got], ["Baron Bigod", "Pump Street Chocolate", "Hawkshead Relish"])
        self.assertEqual(got[0]["slug"], "dl-baron-bigod")
        self.assertEqual(got[0]["src"], n.DELIS[0] + "/collections/all?page=4")

    def test_partridges_blank_types_kept(self):
        page = ('{"vendor":"Partridges","type":""},{"vendor":"Tregothnan","type":""},'
                '{"vendor":"Booja Booja","type":""},{"vendor":"Brand","type":""}')
        got = n.delis_names([(page, n.DELIS[1] + "/collections/all?page=2")])
        self.assertEqual([e["name"] for e in got], ["Tregothnan"])

    def test_both_delis_keyed_on_vendor(self):
        a = ('{"vendor":"Baron Bigod","type":"Cheese"}', n.DELIS[0] + "/collections/all")
        b = ('{"vendor":"Baron Bigod","type":"Cheese"}', n.DELIS[1] + "/collections/all")
        self.assertEqual(len(n.delis_names([a, b])), 1)

    def test_registered(self):
        self.assertIn("delis", n.SOURCES)
        self.assertIn("delis", n.RANGE_SOURCES)
        self.assertIn("delis", n.REVISIT_SKIP)


class NameVariantsTest(unittest.TestCase):
    def test_trailing_trade_words(self):
        self.assertEqual(n.name_variants("Colston Bassett Dairy"), ["Colston Bassett Dairy", "Colston Bassett"])
        self.assertEqual(n.name_variants("The Fine Cheese Co."), ["The Fine Cheese Co.", "The Fine Cheese"])
        self.assertEqual(n.name_variants("Charles Martell & Son"), ["Charles Martell & Son", "Charles Martell"])

    def test_bare_word_not_tried(self):
        self.assertEqual(n.name_variants("Butlers Farmhouse Cheeses"), ["Butlers Farmhouse Cheeses", "Butlers Farmhouse"])
        self.assertEqual(n.name_variants("Godminster"), ["Godminster"])
        self.assertEqual(n.name_variants("Keen's Cheddar"), ["Keen's Cheddar"])

    def test_stripped_domain_passes_domain_check(self):
        self.assertTrue(n.domain_ok("https://www.colstonbassett.com/", "Colston Bassett"))


class RevisitTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()

        def w(name, rows):
            with open(os.path.join(self.dir, name), "w") as fh:
                for r in rows:
                    fh.write(__import__("json").dumps(r) + "\n")
        w("cotswold_fayre_done.jsonl", [{"slug": "cf-bold-bean-co", "site": ""}, {"slug": "cf-odysea", "site": ""},
                                        {"slug": "cf-grain-up-co", "site": "https://www.grainup.co.uk/"}])
        w("clf_done.jsonl", [{"slug": "bold-bean-co", "site": ""}])
        w("bfff_done.jsonl", [{"slug": "flynn-s-fine-foods", "site": ""}, {"slug": "quorn", "site": ""}])
        w("cheeseshops_done.jsonl", [{"slug": "cs-colston-bassett-dairy", "site": ""}])
        w("grocery_gazette_done.jsonl", [{"slug": "brand-lands-in-tesco-co", "site": ""}])

    def test_only_unfound_names_with_a_shorter_name(self):
        got = {e["slug"]: e for e in n.revisit_entries(self.dir)}
        self.assertEqual(got["clf:bold-bean-co"]["variants"], ["Bold Bean"])
        self.assertEqual(got["clf:bold-bean-co"]["name"], "Bold Bean Co")
        self.assertNotIn("cotswold_fayre:cf-odysea", got)  # nothing shorter to try
        self.assertNotIn("cotswold_fayre:cf-grain-up-co", got)  # already found
        self.assertNotIn("cotswold_fayre:cf-bold-bean-co", got)  # the same names are tried once (clf came first)
        self.assertFalse([k for k in got if k.startswith(("cheeseshops:", "grocery_gazette:"))])

    def test_bfff_gets_the_full_name_too(self):
        got = {e["slug"]: e for e in n.revisit_entries(self.dir)}
        self.assertEqual(got["bfff:flynn-s-fine-foods"]["variants"], ["Flynn's Fine Foods", "Flynn's Fine"])
        self.assertEqual(got["bfff:quorn"]["variants"], ["Quorn"])

    def test_registered(self):
        self.assertIn("revisit", n.SOURCES)

    def test_trailing_and_dropped(self):
        self.assertEqual(n.name_variants("Cooks and Co"), ["Cooks and Co"])
        self.assertEqual(n.name_variants("Smith and Jones and Co"), ["Smith and Jones and Co", "Smith and Jones"])


class SiteLabelTest(unittest.TestCase):
    def test_same_label_across_tlds(self):
        self.assertEqual(n.site_label("pacificwestfoods.com"), "pacificwestfoods")
        self.assertEqual(n.site_label("www.pacificwestfoods.co.uk"), "pacificwestfoods")
        self.assertEqual(n.site_label("bart-ingredients.co.uk"), "bart-ingredients")

    def test_short_or_subdomain_labels_not_used(self):
        self.assertEqual(n.site_label("bold.co.uk"), "")
        self.assertEqual(n.site_label("shop.example.com"), "")


if __name__ == "__main__":
    unittest.main()
