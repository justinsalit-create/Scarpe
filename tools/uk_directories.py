"""UK brand lane, route 3: food & drink directories, award lists, market trader lists and member directories
that link to each brand's own website (sources verified 2026-12-17, see results/uk/STATUS.md).

Per source: seed pages (HTML listing, sitemap XML, or a WP Google Maps markers JSON) -> either the brand links
on the listing itself, or profile pages (matched by a URL pattern) -> the brand's website link (and any email
shown on the profile). Each brand site is then checked exactly as in tools/uk_brands.py: live, UK signal,
email published on the brand's own site / own domain, MX check, dedupe. Round files go to results/uk/.
"""
import argparse
import html as htmlmod
import concurrent.futures as cf
import datetime
import json
import os
import re
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from londonfood import emails, http, validate  # noqa: E402
import uk_brands as ub  # noqa: E402
import uk_cc  # noqa: E402
import uk_namelist  # noqa: E402  (publisher / trade-body link filter)

LETTERS = "abcdefghijklmnopqrstuvwxyz"
FFS_COUNTIES = ("bedfordshire", "berkshire", "bristol", "buckinghamshire", "cambridgeshire", "cheshire", "cornwall",
                "county-durham", "cumbria", "derbyshire", "devon", "dorset", "essex", "gloucestershire",
                "greater-manchester", "hampshire", "herefordshire", "hertfordshire", "kent", "lancashire",
                "leicestershire", "lincolnshire", "merseyside", "norfolk", "northamptonshire", "northumberland",
                "oxfordshire", "shropshire", "somerset", "staffordshire", "suffolk", "surrey", "tyne-and-wear",
                "warwickshire", "west-midlands", "wiltshire", "worcestershire")
# farm shop pages per county (plus ones with no producer page), then the producer pages (some use other slugs)
FFS_PAGES = (FFS_COUNTIES + ("east-riding-of-yorkshire", "east-sussex", "greater-london", "isle-of-wight",
                             "north-yorkshire", "nottinghamshire", "south-yorkshire", "west-sussex", "west-yorkshire",
                             "wales", "uk", "fs-delivering", "fs-nationwide", "uk-producers-directory",
                             "find-a-producer", "yorkshire-producers", "london-producers", "sussex-producers",
                             "nottingham-producers", "i-o-w-producers")
             + tuple(f"{c}-producers" for c in FFS_COUNTIES if c not in ("nottinghamshire",)))
# adverts on Fabulous Farm Shops pages: trade shows, campervan stopovers, a farming charity, Great Taste's publisher
FFS_ADS = r"britstops|hale-events|artisanlink|thesourcetradeshow|sourceroadshow|expowestcornwall|" \
          r"farmshopanddelishow|rabi\.org|gff\.co\.uk|fabulousfarmshops|adecko"
# name: (seed urls, profile url regex or None (brand links are on the listing), default category)
WIKIDATA = "https://query.wikidata.org/sparql?format=json&query={}"
WINCATS = ("food-and-drink", "accessories-and-clothing", "decorations-and-homeware", "makers-market", "bath-and-body",
           "childrens", "sustainable", "new", "other", "hampshire-fare-chalet")
SOURCES = {
    "Beer Today brewery directory": (
        ["https://beertoday.co.uk/directory/breweries/breweries-1-to-9/",
         "https://beertoday.co.uk/directory/breweries/b/", "https://beertoday.co.uk/directory/breweries/breweries-w-2/",
         "https://beertoday.co.uk/directory/breweries/cuckoo-breweries-0124/"]
        + [f"https://beertoday.co.uk/directory/breweries/breweries-{c}/" for c in LETTERS if c not in "bw"],
        None, "Beer & cider"),
    "Sussex Food & Drink directory": (["https://sussexfoodanddrink.org/wp-json/wpgmza/v1/markers"], None,
                                      "Speciality food"),
    "Roasterlist UK roasters": (["https://roasterlist.pages.dev/uk-coffee-roasters/",
                                 "https://roasterlist.pages.dev/wholesale-coffee-roasters/"], r"/roaster/[^/]+/?$",
                                "Coffee & tea"),
    "Food & Drink Wales directory": (["https://foodinnovation.wales/directory-entry-sitemap.xml"],
                                     r"/directory-entry/[^/]+/?$", "Speciality food"),
    "BBC Good Food Show exhibitors": (["https://www.goodfoodshow.com/exhibitor-sitemap.xml"],
                                      r"/exhibitor-list/[^/]+/?$", "Speciality food"),
    "Hampshire Fare members": (["https://hampshirefare.co.uk/directory-search/"] +
                               [f"https://hampshirefare.co.uk/directory-search/page/{n}/" for n in range(2, 48)],
                               r"/member/[^/]+/?$", "Speciality food"),
    "Speciality Food Magazine directory": ([f"https://www.specialityfoodmagazine.com/directory/{c}"
                                            for c in list(LETTERS[:23]) + ["xyz"]], None, "Speciality food"),
    # Gin Guild Ginopedia retired 2026-12-30: theginguild.com robots.txt disallows / for ClaudeBot.
    "Great British Food Awards": (["https://greatbritishfoodawards.com/best-british-food-and-drink"],
                                  r"/best-british-food-and-drink/[^/]+/?$", "Speciality food"),
    "Food Drink Devon members": ([f"https://food-and-drink-devon.destination-vouchers.co.uk/members?page={n}"
                                  for n in range(1, 22)], r"/members/[^/?]+$", "Speciality food"),
    "Produced in Kent": (["https://producedinkent.co.uk/sitemap.xml"], r"/producers/[^/]+/?$", "Speciality food"),
    "London Farmers' Markets producers": (["https://www.lfm.org.uk/producers/"], r"/producers/[^/]+/?$",
                                          "Speciality food"),
    "Deliciously Yorkshire members": (["https://deliciouslyorkshire.co.uk/our-members/"] +
                                      [f"https://deliciouslyorkshire.co.uk/member_category/{r}/page/{n}/"
                                       for r in ("west-yorkshire-4", "north-yorkshire-2", "south-yorkshire-2",
                                                 "east-yorkshire-2", "producer-2", "retailer-2", "bakery-3", "other")
                                       for n in range(1, 12)],
                                      r"/member/[^/]+/?$", "Speciality food"),
    "Borough Market traders": (["https://boroughmarket.org.uk/sitemap_index.xml"], r"/traders/[^/]+/?$",
                               "Speciality food"),
    "Taste of London producers": (["https://london.tastefestivals.com/artisan-producers/"], None, "Speciality food"),
    "Scotch Whisky Association members": (["https://scotch-whisky.org.uk/join-us/members-directory"], None,
                                          "Spirits"),
    "UKTIA tea directory": (["https://www.tea.co.uk/tea-directory/businesses"], None, "Coffee & tea"),
    "Free From Food Awards winners": (["https://freefromfoodawards.co.uk/2021-winners/",
                                       "https://freefromfoodawards.co.uk/2020-winners/",
                                       "https://freefromfoodawards.co.uk/halloween-medallists/",
                                       "https://freefromfoodawards.co.uk/2014-2019-winners/"], None, "Speciality food"),
    "Made in Cumbria": (["https://madeincumbria.co.uk/directory-sitemap.xml"], r"/directory/[^/]+/?$",
                        "Speciality food"),
    "Cider UK members": (["https://cideruk.com/meet-our-members/"], None, "Beer & cider"),
    "English Whisky Guild": (["https://www.englishwhiskyguild.com/"], None, "Spirits"),
    "Genuine Jersey producers": (["https://www.genuinejersey.je/members/"], r"/producers/[^/]+/?$",
                                 "Speciality food"),
    "Specialist Cheesemakers Association": ([f"https://specialistcheesemakers.co.uk/membership/member-directory?page={n}"
                                             for n in range(1, 33)] +
                                            [f"https://specialistcheesemakers.co.uk/membership/order-specialist-cheese-online?page={n}"
                                             for n in range(1, 10)], None, "Cheese & dairy"),
    "Love British Food directory": (["https://lovebritishfood.co.uk/sitemap.xml"], r"/food-directory-[a-z-]+/\d+/?$",
                                    "Speciality food"),
    "Surrey Hills Enterprises": (["https://surreyhills.org/business-sitemap.xml"], r"^/business/[a-z0-9-]+/?$",
                                 "Speciality food"),
    "Visit Lancashire producers": ([f"https://visitlancashire.com/food-and-drink/lancashire-food-produce/lancashire-producers?p={n}"
                                    for n in range(1, 10)], r"^/business-directory/[a-z0-9-]+/?$", "Speciality food"),
    "Wikipedia UK cider producers": (["https://en.wikipedia.org/wiki/List_of_cider_and_perry_producers_in_the_United_Kingdom"],
                                     None, "Beer & cider"),
    "Somerset Farmers' Markets": ([f"https://www.somersetfarmersmarkets.co.uk/producers/{c}/" for c in
                                   ("meats", "drinks", "preserves-and-honey", "speciality-products", "bakery",
                                    "dairy", "fruit-and-vegetables", "fish", "crafts")],
                                  r"^/(?!producers/)[a-z0-9-]+/?$", "Speciality food"),
    "Pasture for Life farmers": (["https://www.pastureforlife.org/about-us/our-farmers"], None, "Farm & farm shop"),
    # Made in Britain members retired 2026-12-30: madeinbritain.org robots.txt disallows / for ClaudeBot and anthropic-ai.
    "In North Somerset food": (["https://food.innorthsomerset.co.uk/directory/"], r"^/business/[a-z0-9-]+/?$",
                               "Speciality food"),
    "East Lothian food and drink": (["https://scotlandsfooddrinkcounty.com/directory/"], r"^/producers/[a-z0-9-]+/?$",
                                    "Speciality food"),
    "Inside Wiltshire producers": (["https://www.insidewiltshire.co.uk/food-and-drink/wiltshire-producers/"], None,
                                   "Speciality food"),
    "Badminton food and drink exhibitors": (["https://www.badminton-horse.co.uk/exhibitor/the-world-of-food-and-drink"],
                                            None, "Speciality food"),
    "Sussex Winelands": (["https://sussexwinelands.com/"], r"^/location/[a-z-]+/[a-z-]+/?$", "Wine"),
    "Vineyards of Hampshire": (["https://www.vineyardsofhampshire.co.uk/"], None, "Wine"),
    "High Peak Produce Showcase": (["https://visitpeakdistrict.com/industry/the-high-peak-produce-showcase"], None,
                                   "Speciality food"),
    "Welsh Perry & Cider Society": (["https://www.welshcider.co.uk/welsh-producers"], None, "Beer & cider"),
    "Product of Cornwall members": (["https://www.cornwall.gov.uk/business-trading-and-licences/business-regulatory-support/our-services/accreditation-schemes/product-of-cornwall/"],
                                    None, "Speciality food"),
    "Haverfordwest Farmers' Market": (["https://cms.pembrokeshire.gov.uk/produce/haverfordwest-farmers-market-list-of-traders"],
                                      None, "Speciality food"),
    "Wild About Argyll producers": (["https://www.wildaboutargyll.co.uk/eat-and-drink/local-producers"], None,
                                    "Speciality food"),
    # Wikidata UK breweries, wineries, distilleries retired 2026-12-30: query.wikidata.org robots.txt disallows /sparql for *.
    # wave 2 (research agent, 2026-12-17)
    "Make It British best-of-british": (["https://makeitbritish.co.uk/post-sitemap.xml"], "list:/best-of-british/",
                                        "Home & lifestyle"),
    "Make It British accelerator brands": (["https://makeitbritish.co.uk/british-brand-accelerator-client-directory/"],
                                           None, "Home & lifestyle"),
    "Free From Skincare Awards finalists": ([f"https://freefromskincareawards.co.uk/finalists/finalists-{y}/"
                                             for y in range(2021, 2026)] +
                                            [f"https://freefromskincareawards.co.uk/finalists/shortlist-{y}/"
                                             for y in (2017, 2018)], None, "Beauty & personal care"),
    "UKFT members": (["https://ukft.org/who-we-are/about-us/members"], None, "Fashion"),
    # Artisan Founder brand directory retired 2026-12-30: artisanfounder.com robots.txt disallows / for ClaudeBot.
    "Dumfries & Galloway Food & Drink": (["https://www.dgfoodanddrink.com/post_outlets-sitemap.xml"],
                                         r"^/outlet/[a-z0-9-]+/?$", "Speciality food"),
    "Undiscovered Scotland links": ([f"https://www.undiscoveredscotland.co.uk/uslinks/{p}.html" for p in
                                     ("food", "breweries", "craft", "jewellery", "pottery", "knitwear", "scotch",
                                      "sweets", "fish", "drinks")], None, "Speciality food"),
    "Burghley Horse Trials exhibitors": ([f"https://burghley-horse.co.uk/shopping/alpha/{c}" for c in LETTERS] +
                                         ["https://burghley-horse.co.uk/food-drink"] +
                                         [f"https://burghley-horse.co.uk/food-drink/p{n}" for n in range(2, 7)],
                                         None, "Home & lifestyle"),
    "Highland Food & Drink producers": ([f"https://highlandfoodanddrink.org/wp-json/wp/v2/posts?per_page=100&page={n}"
                                         f"&categories_exclude=78,57&_fields=link,content" for n in range(1, 5)],
                                        None, "Speciality food"),
    "Scottish Food Guide": ([f"https://scottishfoodguide.com/wp-json/geodir/v2/places?per_page=100&page={n}"
                             for n in (1, 2, 3)], None, "Speciality food"),
    "Bath Christmas Market stallholders": ([f"https://www.bathchristmasmarket.co.uk/stallholders?page={n}"
                                            for n in range(0, 10)], r"^/stallholder/[a-z0-9-]+/?$", "Home & lifestyle"),
    "Positive Luxury brands": (["https://www.positiveluxury.com/our-members-sitemap.xml"],
                               r"^/brands-to-trust/[a-z0-9-]+/?$", "Home & lifestyle"),
    "Fairtrade UK brands": (["https://www.fairtrade.org.uk/buying-fairtrade/"], None, "Speciality food"),
    "Brecon Beacons Food Festival": (["https://breconbeaconsfoodfestival.co.uk/?p=70"], None, "Speciality food"),
    "Isle of Man Food & Drink exhibitors": (["https://www.iomfoodanddrink.com/exhibitors"], None, "Speciality food"),
    "Wine of England directory": (["https://wineofengland.co.uk/the-english-wine-directory/"], None, "Wine"),
    "Living North Yorkshire producers": (["https://livingnorth.com/article/yorkshires-best-artisan-producers"], None,
                                         "Speciality food"),
    "Braintree local food suppliers": (["https://www.braintree.gov.uk/directory/125/local-food-suppliers-directory-and-map/category/782"],
                                       r"^/directory-record/\d+/[a-z0-9-]+/?$", "Speciality food"),
    "Alcester Food Festival": (["https://www.alcesterfoodfestival.org.uk/exhibitorslisting"], None, "Speciality food"),
    "Bramham Horse Trials food hall": (["https://bramham-horse.co.uk/foodhall/"], None, "Speciality food"),
    # wave 3 (2026-12-18)
    "Open Food Network UK producers": (["https://openfoodnetwork.org.uk/producers"], "fn:ofn", "Speciality food"),
    # Real Bread Campaign map retired 2026-12-29: sustainweb.org robots.txt disallows /processors/.
    # SIBA brewery finder retired 2026-12-30: indiebeer.uk robots.txt disallows / for ClaudeBot and anthropic-ai.
    "Hampshire Fare members": (["https://hampshirefare.co.uk/directory-search/"] +
                               [f"https://hampshirefare.co.uk/directory-search/page/{n}/" for n in range(2, 48)],
                               r"/member/[^/]+/?$", "Speciality food"),
    "Speciality Food Magazine directory": ([f"https://www.specialityfoodmagazine.com/directory/{c}"
                                            for c in list(LETTERS[:23]) + ["xyz"]], None, "Speciality food"),
    # Gin Guild Ginopedia retired 2026-12-30: theginguild.com robots.txt disallows / for ClaudeBot.
    "Great British Food Awards": (["https://greatbritishfoodawards.com/best-british-food-and-drink"],
                                  r"/best-british-food-and-drink/[^/]+/?$", "Speciality food"),
    "Food Drink Devon members": ([f"https://food-and-drink-devon.destination-vouchers.co.uk/members?page={n}"
                                  for n in range(1, 22)], r"/members/[^/?]+$", "Speciality food"),
    "Produced in Kent": (["https://producedinkent.co.uk/sitemap.xml"], r"/producers/[^/]+/?$", "Speciality food"),
    "London Farmers' Markets producers": (["https://www.lfm.org.uk/producers/"], r"/producers/[^/]+/?$",
                                          "Speciality food"),
    "Deliciously Yorkshire members": (["https://deliciouslyorkshire.co.uk/our-members/"] +
                                      [f"https://deliciouslyorkshire.co.uk/member_category/{r}/page/{n}/"
                                       for r in ("west-yorkshire-4", "north-yorkshire-2", "south-yorkshire-2",
                                                 "east-yorkshire-2", "producer-2", "retailer-2", "bakery-3", "other")
                                       for n in range(1, 12)],
                                      r"/member/[^/]+/?$", "Speciality food"),
    "Borough Market traders": (["https://boroughmarket.org.uk/sitemap_index.xml"], r"/traders/[^/]+/?$",
                               "Speciality food"),
    "Taste of London producers": (["https://london.tastefestivals.com/artisan-producers/"], None, "Speciality food"),
    "Scotch Whisky Association members": (["https://scotch-whisky.org.uk/join-us/members-directory"], None,
                                          "Spirits"),
    "UKTIA tea directory": (["https://www.tea.co.uk/tea-directory/businesses"], None, "Coffee & tea"),
    "Free From Food Awards winners": (["https://freefromfoodawards.co.uk/2021-winners/",
                                       "https://freefromfoodawards.co.uk/2020-winners/",
                                       "https://freefromfoodawards.co.uk/halloween-medallists/",
                                       "https://freefromfoodawards.co.uk/2014-2019-winners/"], None, "Speciality food"),
    "Made in Cumbria": (["https://madeincumbria.co.uk/directory-sitemap.xml"], r"/directory/[^/]+/?$",
                        "Speciality food"),
    "Cider UK members": (["https://cideruk.com/meet-our-members/"], None, "Beer & cider"),
    "English Whisky Guild": (["https://www.englishwhiskyguild.com/"], None, "Spirits"),
    "Genuine Jersey producers": (["https://www.genuinejersey.je/members/"], r"/producers/[^/]+/?$",
                                 "Speciality food"),
    "Specialist Cheesemakers Association": ([f"https://specialistcheesemakers.co.uk/membership/member-directory?page={n}"
                                             for n in range(1, 33)] +
                                            [f"https://specialistcheesemakers.co.uk/membership/order-specialist-cheese-online?page={n}"
                                             for n in range(1, 10)], None, "Cheese & dairy"),
    "Love British Food directory": (["https://lovebritishfood.co.uk/sitemap.xml"], r"/food-directory-[a-z-]+/\d+/?$",
                                    "Speciality food"),
    "Surrey Hills Enterprises": (["https://surreyhills.org/business-sitemap.xml"], r"^/business/[a-z0-9-]+/?$",
                                 "Speciality food"),
    "Visit Lancashire producers": ([f"https://visitlancashire.com/food-and-drink/lancashire-food-produce/lancashire-producers?p={n}"
                                    for n in range(1, 10)], r"^/business-directory/[a-z0-9-]+/?$", "Speciality food"),
    "Wikipedia UK cider producers": (["https://en.wikipedia.org/wiki/List_of_cider_and_perry_producers_in_the_United_Kingdom"],
                                     None, "Beer & cider"),
    "Somerset Farmers' Markets": ([f"https://www.somersetfarmersmarkets.co.uk/producers/{c}/" for c in
                                   ("meats", "drinks", "preserves-and-honey", "speciality-products", "bakery",
                                    "dairy", "fruit-and-vegetables", "fish", "crafts")],
                                  r"^/(?!producers/)[a-z0-9-]+/?$", "Speciality food"),
    "Pasture for Life farmers": (["https://www.pastureforlife.org/about-us/our-farmers"], None, "Farm & farm shop"),
    # Made in Britain members retired 2026-12-30: madeinbritain.org robots.txt disallows / for ClaudeBot and anthropic-ai.
    "In North Somerset food": (["https://food.innorthsomerset.co.uk/directory/"], r"^/business/[a-z0-9-]+/?$",
                               "Speciality food"),
    "East Lothian food and drink": (["https://scotlandsfooddrinkcounty.com/directory/"], r"^/producers/[a-z0-9-]+/?$",
                                    "Speciality food"),
    "Inside Wiltshire producers": (["https://www.insidewiltshire.co.uk/food-and-drink/wiltshire-producers/"], None,
                                   "Speciality food"),
    "Badminton food and drink exhibitors": (["https://www.badminton-horse.co.uk/exhibitor/the-world-of-food-and-drink"],
                                            None, "Speciality food"),
    "Sussex Winelands": (["https://sussexwinelands.com/"], r"^/location/[a-z-]+/[a-z-]+/?$", "Wine"),
    "Vineyards of Hampshire": (["https://www.vineyardsofhampshire.co.uk/"], None, "Wine"),
    "High Peak Produce Showcase": (["https://visitpeakdistrict.com/industry/the-high-peak-produce-showcase"], None,
                                   "Speciality food"),
    "Welsh Perry & Cider Society": (["https://www.welshcider.co.uk/welsh-producers"], None, "Beer & cider"),
    "Product of Cornwall members": (["https://www.cornwall.gov.uk/business-trading-and-licences/business-regulatory-support/our-services/accreditation-schemes/product-of-cornwall/"],
                                    None, "Speciality food"),
    "Haverfordwest Farmers' Market": (["https://cms.pembrokeshire.gov.uk/produce/haverfordwest-farmers-market-list-of-traders"],
                                      None, "Speciality food"),
    "Wild About Argyll producers": (["https://www.wildaboutargyll.co.uk/eat-and-drink/local-producers"], None,
                                    "Speciality food"),
    # Wikidata UK breweries, wineries, distilleries retired 2026-12-30: query.wikidata.org robots.txt disallows /sparql for *.
    # wave 2 (research agent, 2026-12-17)
    "Make It British best-of-british": (["https://makeitbritish.co.uk/post-sitemap.xml"], "list:/best-of-british/",
                                        "Home & lifestyle"),
    "Make It British accelerator brands": (["https://makeitbritish.co.uk/british-brand-accelerator-client-directory/"],
                                           None, "Home & lifestyle"),
    "Free From Skincare Awards finalists": ([f"https://freefromskincareawards.co.uk/finalists/finalists-{y}/"
                                             for y in range(2021, 2026)] +
                                            [f"https://freefromskincareawards.co.uk/finalists/shortlist-{y}/"
                                             for y in (2017, 2018)], None, "Beauty & personal care"),
    "UKFT members": (["https://ukft.org/who-we-are/about-us/members"], None, "Fashion"),
    # Artisan Founder brand directory retired 2026-12-30: artisanfounder.com robots.txt disallows / for ClaudeBot.
    "Dumfries & Galloway Food & Drink": (["https://www.dgfoodanddrink.com/post_outlets-sitemap.xml"],
                                         r"^/outlet/[a-z0-9-]+/?$", "Speciality food"),
    "Undiscovered Scotland links": ([f"https://www.undiscoveredscotland.co.uk/uslinks/{p}.html" for p in
                                     ("food", "breweries", "craft", "jewellery", "pottery", "knitwear", "scotch",
                                      "sweets", "fish", "drinks")], None, "Speciality food"),
    "Burghley Horse Trials exhibitors": ([f"https://burghley-horse.co.uk/shopping/alpha/{c}" for c in LETTERS] +
                                         ["https://burghley-horse.co.uk/food-drink"] +
                                         [f"https://burghley-horse.co.uk/food-drink/p{n}" for n in range(2, 7)],
                                         None, "Home & lifestyle"),
    "Highland Food & Drink producers": ([f"https://highlandfoodanddrink.org/wp-json/wp/v2/posts?per_page=100&page={n}"
                                         f"&categories_exclude=78,57&_fields=link,content" for n in range(1, 5)],
                                        None, "Speciality food"),
    "Scottish Food Guide": ([f"https://scottishfoodguide.com/wp-json/geodir/v2/places?per_page=100&page={n}"
                             for n in (1, 2, 3)], None, "Speciality food"),
    "Bath Christmas Market stallholders": ([f"https://www.bathchristmasmarket.co.uk/stallholders?page={n}"
                                            for n in range(0, 10)], r"^/stallholder/[a-z0-9-]+/?$", "Home & lifestyle"),
    "Positive Luxury brands": (["https://www.positiveluxury.com/our-members-sitemap.xml"],
                               r"^/brands-to-trust/[a-z0-9-]+/?$", "Home & lifestyle"),
    "Fairtrade UK brands": (["https://www.fairtrade.org.uk/buying-fairtrade/"], None, "Speciality food"),
    "Brecon Beacons Food Festival": (["https://breconbeaconsfoodfestival.co.uk/?p=70"], None, "Speciality food"),
    "Isle of Man Food & Drink exhibitors": (["https://www.iomfoodanddrink.com/exhibitors"], None, "Speciality food"),
    "Wine of England directory": (["https://wineofengland.co.uk/the-english-wine-directory/"], None, "Wine"),
    "Living North Yorkshire producers": (["https://livingnorth.com/article/yorkshires-best-artisan-producers"], None,
                                         "Speciality food"),
    "Braintree local food suppliers": (["https://www.braintree.gov.uk/directory/125/local-food-suppliers-directory-and-map/category/782"],
                                       r"^/directory-record/\d+/[a-z0-9-]+/?$", "Speciality food"),
    "Alcester Food Festival": (["https://www.alcesterfoodfestival.org.uk/exhibitorslisting"], None, "Speciality food"),
    "Bramham Horse Trials food hall": (["https://bramham-horse.co.uk/foodhall/"], None, "Speciality food"),
    # wave 3 (2026-12-18)
    "Open Food Network UK producers": (["https://openfoodnetwork.org.uk/producers"], "fn:ofn", "Speciality food"),
    # Real Bread Campaign map retired 2026-12-29: sustainweb.org robots.txt disallows /processors/.
    # SIBA brewery finder retired 2026-12-30: indiebeer.uk robots.txt disallows / for ClaudeBot and anthropic-ai.
    # Coffeeblog UK roasters retired 2026-12-30: coffeeblog.co.uk robots.txt disallows / for ClaudeBot and anthropic-ai.
    "Hampshire Fare members": (["https://hampshirefare.co.uk/wp-sitemap-posts-member-1.xml"], r"/member/[^/]+/?$",
                               "Speciality food"),
    "Speciality Food Magazine directory": ([f"https://www.specialityfoodmagazine.com/directory/P{n}"
                                            for n in range(0, 300, 25)], None, "Speciality food"),
    "Food & Drink Devon members": ([f"https://food-and-drink-devon.destination-vouchers.co.uk/members?page={n}"
                                    for n in range(1, 23)], r"/members/[^/?#]+$", "Speciality food"),
    "Produced in Kent": (["https://www.producedinkent.co.uk/sitemap_sections_9_0.xml"], r"/producers/[^/]+/?$",
                         "Speciality food"),
    "Spirit of Christmas Fair brands": ([f"https://www.spiritofchristmasfair.co.uk/z-brand-list-2026?page={n}"
                                         for n in range(1, 8)], r"/exhibitors/[^/?#]+$", "Home & lifestyle"),
    "Happerley members": (["https://happerley.co.uk/browse_members"], r"/browse_(organisations|retailers)/\d+",
                          "Speciality food"),
    "London Farmers' Markets producers": (["https://www.lfm.org.uk/producers/"], r"/producers/[^/]+/?$",
                                          "Speciality food"),
    "Love From Scotland gift guide": (["https://www.lovefromscotland.co.uk/the-scottish-christmas-gift-guide-sustainable-independent-design-led/"],
                                      None, "Home & lifestyle"),
    "Love From Scotland coffee roasters": (["https://www.lovefromscotland.co.uk/independent-coffee-roasters-in-scotland/"],
                                           None, "Coffee & tea"),
    "Specialist Cheesemakers Association": (["https://specialistcheesemakers.co.uk/"], None, "Cheese & dairy"),
    "Visit Isle of Wight local produce": ([f"https://www.visitisleofwight.co.uk/eat-and-drink/local-produce?p={n}"
                                           for n in range(1, 8)], r"/things-to-do/[^/?#]+-p\d+$", "Speciality food"),
    "Bath Farmers Market traders": (["https://www.bathfarmersmarket.co.uk/our-traders"], None, "Speciality food"),
    "Taste of Northumberland producers": (["https://visitnorthumberland.org.uk/resources-insights/suppliers-to-industry?category=Taste+of+Northumberland+Producer"],
                                          None, "Speciality food"),
    "Cider UK members": (["https://cideruk.com/meet-our-members/"], None, "Beer & cider"),
    "Badminton World of Food & Drink": (["https://www.badminton-horse.co.uk/exhibitor/the-world-of-food-and-drink"],
                                        None, "Speciality food"),
    # wave 4 (2026-12-18)
    "FarmFirst county producers": (["https://farmfirst.pages.dev/counties"], "sub:/counties/[a-z-]+/?$", "Speciality food"),
    "Love British Food county directories": (["https://www.lovebritishfood.co.uk/sitemap.xml"], "list:/food-directory-",
                                             "Speciality food"),
    "Chocolatier.co.uk regional lists": ([f"https://www.chocolatier.co.uk/local-chocolate-shops/{r}/" for r in
                                          "london,south-west-england,south-east-england,scotland,wales,yorkshire,north-west-england,north-east-england,east-of-england,east-midlands,west-midlands,northern-ireland".split(",")] + ["https://www.chocolatier.co.uk/bean-to-bar/"],
                                         None, "Chocolate & sweets"),
    "Visit Lancashire business directory": (["https://www.visitlancashire.com/sitemaps-1-section-businessDirectory-1-sitemap-p1.xml",
                                             "https://www.visitlancashire.com/sitemaps-1-section-businessDirectory-1-sitemap-p2.xml"],
                                            r"/business-directory/[a-z0-9-]+/?$", "Speciality food"),
    "Visit Worcestershire business directory": (["https://visitworcestershire.org/sitemaps-1-section-businessDirectory-1-sitemap-p1.xml",
                                                 "https://visitworcestershire.org/sitemaps-1-section-businessDirectory-1-sitemap-p2.xml"],
                                                r"/business-directory/[a-z0-9-]+/?$", "Speciality food"),
    "Dorset Food & Drink": ([f"https://dorsetfoodanddrink.org/{k}_listings-sitemap.xml" for k in ("food", "drinks", "farm")],
                            r"/(food|drinks|farm)_listings/[a-z0-9-]+/?$", "Speciality food"),
    # Shropshire Food & Drink retired 2026-12-30: shropshirefoodanddrink.co.uk robots.txt disallows / for ClaudeBot.
    # Hampshire Farmers' Markets retired 2026-12-30: hampshirefarmersmarkets.co.uk now answers 403, robots.txt included.
    "Food from Argyll": (["https://foodfromargyll.com/wp-sitemap-posts-member-1.xml"], r"/member/[a-z0-9-]+/?$",
                         "Speciality food"),
    # Edinburgh Farmers' Market retired 2026-12-30: edinburghfarmersmarket.co.uk now answers 403 (StackProtect bot block).
    "BBC Good Food Show exhibitors": ([f"https://www.goodfoodshow.com/{e}/exhibitor-list/?pageOn={n}" for e in
                                       ("festive", "summer", "winter") for n in range(1, 5)],
                                      r"/(festive|summer|winter)/exhibitor-list/[a-z0-9-]+/?$", "Speciality food"),
    "London Coffee Festival exhibitors": (["https://www.londoncoffeefestival.com/exhibitors"], "fn:asp", "Coffee & tea"),
    "Cake & Bake Show exhibitors": (["https://www.thecakeandbakeshow.co.uk/exhibitors"], "fn:asp", "Bakery"),
    "Top Drawer brands": ([f"https://www.topdrawer.co.uk/atozbrands?page={n}" for n in range(1, 25)], "fn:asp",
                          "Home & lifestyle"),
    "Mission Ventures portfolio": (["https://www.missionventures.co.uk/portfolio"], None, "Speciality food"),
    "Visit Worcestershire producers": (["https://visitworcestershire.org/blog/discover-the-best-worcestershire-food-producers-a-taste-of-local-excellence"],
                                       None, "Speciality food"),
    "Find a Maker": (["https://findamaker.co.uk/wp-sitemap-posts-at_biz_dir-1.xml"], r"/directory/[a-z0-9-]+/?$",
                     "Home & lifestyle"),
    "Cockpit Studios makers": (["https://cockpitstudios.org/makers-sitemap.xml"], r"/maker/[a-z0-9-]+/?$", "Jewellery"),
    "Design Nation": ([f"https://designnation.co.uk/work/{c}/" for c in ("jewellery", "ceramics", "textiles", "glass")],
                      r"/profile/[a-z0-9-]+/?$", "Home & lifestyle"),
    "Craft NI directory": (["https://craftni.org/directory/"], r"/makers/[a-z0-9-]+/?$", "Home & lifestyle"),
    "Ceramic Art London": ([f"https://www.ceramicartlondon.com/exhibitor-archive/{y}/" for y in
                            ("2025-archive", "2026-archive", "exhibitors-2027")], r"/exhibitors/[a-z0-9-]+/?$",
                           "Home & lifestyle"),
    "Handmade in Britain fairs": ([f"https://www.handmadeinbritain.co.uk/event/{e}/" for e in
                                   ("handmade-chelsea-the-contemporary-craft-and-design-fair", "handmade-oxford",
                                    "handmade-christmas")], None, "Home & lifestyle"),
    "Made in Cumbria": (["https://madeincumbria.co.uk/directory-sitemap.xml"], r"/directory/[a-z0-9-]+/?$",
                        "Speciality food"),
    "Folksy maker shops": ([f"https://folksy.com/sitemaps/shops/{n}.xml" for n in range(1, 19)],
                           r"^/shops/[A-Za-z0-9_-]+/?$", "Home & lifestyle"),
    # wave 5 (2026-12-18)
    "Invest NI food and drink supplier guide": (["https://www.investni.com/sites/default/files/2026-04/northern-ireland-food-and-drink-supplier-guide.pdf"],
                                                "fn:pdf", "Speciality food"),
    "Welsh Food & Drink Directory (Cardiff Met)": ([f"https://foodinnovation.wales/wp-json/wp/v2/directory-entry?per_page=100&page={n}"
                                                    for n in range(1, 7)], "wp:", "Speciality food"),
    "From Britain With Love makers": ([f"https://frombritainwithlove.com/wp-json/geodir/v2/listing?per_page=100&page={n}"
                                       for n in range(1, 4)], None, "Home & lifestyle"),
    "Chatsworth Country Fair stands": (["https://www.chatsworth.org/media/ss2ntt1d/ccf-trade-stands-19aug26.pdf",
                                        "https://www.chatsworth.org/media/mull5wka/ccf-fine-food-village-19aug26.pdf"],
                                       "fn:pdf", "Home & lifestyle"),
    "Compassionate Shopping Guide brands": ([f"https://compassionateshoppingguide.org/wp-json/wp/v2/{t}?per_page=100&page={n}"
                                             for t in ("csg_brand", "csg_company") for n in (1, 2)], "wp:", "Beauty"),
    "National Craft Butchers members": (["https://nationalcraftbutchers.co.uk/member-directory/"], None, "Meat"),
    "Bee Farmers' Association members": (["https://beefarmers.co.uk/the-bee-farmers-association/members-location-map"],
                                         None, "Honey"),
    "Contemporary Glass Society artists": ([f"https://cgs.org.uk/wp-json/wp/v2/artists?per_page=100&page={n}"
                                            for n in range(1, 16)], "wp:", "Home & lifestyle"),
    "Goldsmiths' Centre craftspeople": (["https://www.goldsmiths-centre.org/community/our-craftspeople"], None,
                                        "Jewellery"),
    "Country & Town House good brands": (["https://www.countryandtownhouse.com/style/good-brands-guide-2024/"], None,
                                         "Home & lifestyle"),
    "British Craft Chocolate winners": (["https://enter.chocolateawards.com/?p=67862"], None, "Chocolate"),
    "Great Food Club producers": ([f"https://greatfoodclub.co.uk/wp-json/wp/v2/businesses?businesstype=907,885,18,214,39,10,17,49&per_page=100&page={n}"
                                   for n in range(1, 5)], None, "Speciality food"),
    # wave 6 (2026-12-18): cruelty-free brands sold in the UK, craft societies and maker fairs
    "PETA cruelty-free brands (UK)": ([f"https://crueltyfree.peta.org/wp-json/wp/v2/company?country-availability=431&per_page=100&page={n}"
                                       for n in range(1, 10)], "wp:", "Beauty"),
    "Heritage Crafts makers": (["https://heritagecrafts.org.uk/makers-sitemap.xml"], r"/maker/[a-z0-9-]+/?$",
                               "Home & lifestyle"),
    "Anglian Potters members": ([f"https://www.anglianpotters.org.uk/wp-json/wp/v2/members?per_page=100&page={n}"
                                 for n in range(1, 4)], "wp:", "Home & lifestyle"),
    "Crafty Fox Market makers": (["https://www.craftyfoxmarket.co.uk/directory/?view=all"], None, "Home & lifestyle"),
    "BABA blacksmiths": (["https://www.baba.org.uk/Member-Directory"], r"/details/\d+", "Home & lifestyle"),
    "Cumbria Crafts exhibitors": (["https://www.cumbriacrafts.co.uk/2026-exhibitors"], None, "Home & lifestyle"),
    # wave 7 (2026-12-18): food festival exhibitors, market traders, Christmas market stallholders
    "Foodies Festival exhibitors": ([f"https://foodiesfestival.com/wp-json/wp/v2/exhibitors?per_page=100&page={n}"
                                     for n in range(1, 5)], "wp:", "Speciality food"),
    "Broadway Market traders": (["https://broadwaymarket.co.uk/wp-sitemap-posts-w2dc_listing-1.xml"],
                                r"/directory/business-listings/[a-z0-9-]+/?$", "Speciality food"),
    "Camden Market shops and food": (["https://www.camdenmarket.com/shops-sitemap.xml",
                                      "https://www.camdenmarket.com/food-drink-sitemap.xml"],
                                     r"^/(shops|food-drink)/[a-z0-9-]+/?$", "Home & lifestyle"),
    "Covent Garden brand directory": (["https://www.coventgarden.london/sitemap.xml"], r"^/brand-directory/[a-z0-9-]+/?$",
                                      "Home & lifestyle"),
    "Royal Cornwall Show trade stands": ([f"https://royalcornwallshow.org/trade-stands-listings?872d5af7_page={n}"
                                          for n in range(1, 40)], None, "Speciality food"),
    # Winchester Cathedral Christmas Market retired 2026-12-30: winchester-cathedral.org.uk robots.txt disallows / for ClaudeBot and anthropic-ai.
    "Aldeburgh Food & Drink producers": (["https://aldeburghfoodanddrink.co.uk/producers/"], None, "Speciality food"),
    "Dartmouth Food Festival exhibitors": (["https://www.dartmouthfoodfestival.com/exhibitors/"], None, "Speciality food"),
    "Ludlow Food Festival exhibitors": (["https://www.ludlowfoodfestival.co.uk/exhibitors-and-vendors"], None,
                                        "Speciality food"),
    "Shrewsbury Market Hall traders": (["https://www.shrewsburymarkethall.co.uk/traders/"], None, "Speciality food"),
    "Guildford Farmers' Market": (["https://www.guildford.gov.uk/FarmersMarket"], None, "Speciality food"),
    "Leeds Corn Exchange shops": (["https://www.leedscornexchange.co.uk/shops"], None, "Home & lifestyle"),
    "Fargo Village tenants": (["https://www.fargovillage.co.uk/tenants-sitemap.xml"], r"^/tenants/[a-z0-9-]+/?$",
                              "Home & lifestyle"),
    "Leaping Bunny brands": ([f"https://www.leapingbunny.org/ShopBrandDetail?BrandId={n}" for n in range(1, 3001)],
                             "direct:", "Beauty"),
    # wave 8 (2026-12-18, food only): trade associations, wine producers, coffee show, farm shop suppliers
    "WineGB producer directory": (["https://winegb.co.uk/producer-directory/"], None, "Wine"),
    "British Frozen Food Federation members": (["https://bfff.co.uk/members/"], r"\?mb=\d+$", "Food producer"),
    "NI Food & Drink Association members": (["https://nifda.co.uk/members-directory/"], None, "Food producer"),
    "Caffe Culture Show exhibitors": (["https://www.caffecultureshow.com/exhibitors"], r"/exhibitors/[a-z0-9-]+/?$",
                                      "Coffee & tea"),
    "Barton Grange farm shop suppliers": (["https://www.bartongrange.co.uk/farm-shop-local-suppliers/"], None,
                                          "Speciality food"),
    "Chilled Food Association members": (["https://www.chilledfood.org/members/"], None, "Food producer"),
    "Seasoning & Spice Association members": (["https://seasoningandspice.org.uk/members"], None, "Spices & sauces"),
    # wave 9 (2026-12-18, food and kitchen only): cider and gin producer profiles, cookshop suppliers, food markets
    "CAMRA cider and perry producers": (["https://camra.org.uk/sitemaps/cider_producers_0.xml"],
                                        r"^/producer/[a-z0-9-]+$", "Beer & cider"),
    # Gin Foundry gin profiles retired 2026-12-30: ginfoundry.com robots.txt disallows / for ClaudeBot and anthropic-ai.
    "Bira cookshop suppliers": (["https://bira.co.uk/sitemap.xml"], r"^/suppliers/[a-z0-9-]+/?$",
                                "Kitchen & cookware"),
    "Frome Independent food and drink traders": ([f"https://thefromeindependent.org.uk/sector/food-drink?page={n}"
                                                  for n in range(1, 6)], r"^/trader/[a-z0-9-]+/?$", "Speciality food"),
    "Appetite for Angus members": (["https://www.appetiteforangus.com/our-members/"], r"^/atc-member/[a-z0-9-]+/?$",
                                   "Speciality food"),
    "Vegan Recipe Club vegan food companies": (["https://www.veganrecipeclub.org.uk/articles/big-list-vegan-food-companies/"],
                                               None, "Health food"),
    "Three Counties Cider & Perry members": (["https://tccpa.co.uk/wp-sitemap-posts-member-1.xml"],
                                             r"^/member/[a-z0-9-]+/?$", "Beer & cider"),
    "Food from Fife members": ([f"https://foodfromfife.co.uk/wp-json/wp/v2/meet-the-member?per_page=100"], "wp:",
                               "Speciality food"),
    # 2026-12-30: KD Media drinks awards winners pages (public, robots.txt allows all; each winner links its own
    # site). Sponsor, supplier and media links on the same pages are dropped by AWARD_SPONSOR below.
    "Scottish Gin Awards winners": ([f"https://www.scottishginawards.co.uk/sga/winners/winners-{y}"
                                     for y in range(2017, 2027)], None, "Spirits"),
    "Scottish Beer Awards winners": ([f"https://www.scottishbeerawards.co.uk/sba/winners/winners-{y}"
                                      for y in range(2017, 2027)], None, "Beer & cider"),
    "Scottish Whisky Awards winners": ([f"https://www.scottishwhiskyawards.org.uk/swa/winners/winners-{y}"
                                        for y in range(2019, 2027)], None, "Spirits"),
    # 2026-12-31: Countryside Alliance Awards ("Rural Oscars") finalists and champions pages, 2024-2026 (public,
    # robots.txt allows; each finalist links its own site). Categories mix butchers, farm shops, local food and
    # drink, pubs and village shops with non-food rural enterprises, so the food check (MIXED) applies.
    "Countryside Alliance Awards finalists and champions": (
        [f"https://www.countryside-alliance.org/{p}" for p in (
            "awards", "campaigns/countryside-alliance-awards/finalists",
            "campaigns/countryside-alliance-awards/announcing-the-2024-countryside-alliance-awards-finalists",
            "campaigns/countryside-alliance-awards/final-set-of-countryside-alliance-awards-winners-announced",
            "campaigns/countryside-alliance-awards/introducing-our-countryside-alliance-awards-2024-champions",
            "campaigns/countryside-alliance-awards/northern-irish-rural-businesses-honoured-at-countryside-alliance-awards",
            "campaigns/countryside-alliance-awards/rural-businesses-honoured-at-scottish-countryside-alliance-awards-reception",
            "campaigns/countryside-alliance-awards/voting-now-open-choose-the-winners-of-the-countryside-alliance-awards-in-scotland-wales-and-northern-ireland",
            "campaigns/countryside-alliance-awards/welsh-businesses-crowned-at-countryside-alliance-awards-welsh-reception",
            "news-content-type/announcing-south-west-englands-2026-countryside-alliance-awards-finalists",
            "news-content-type/announcing-the-2026-countryside-alliance-awards-finalists-for-the-midlands",
            "news-content-type/announcing-the-east-of-englands-2026-countryside-alliance-awards-finalists",
            "news-content-type/announcing-the-north-of-englands-2026-countryside-alliance-awards-finalists",
            "news-content-type/countryside-alliance-awards-2026-english-regional-winners",
            "news-content-type/countryside-alliance-awards-2026-scotland-champions-announced",
            "news-content-type/countryside-alliance-awards-2026-welsh-champions-announced",
            "news-content-type/englands-best-rural-businesses-crowned-in-2026-countryside-alliance-awards",
            "news-content-type/national-rural-champions-for-2026-crowned-in-house-of-lords",
            "resources/news/champions-crowned-in-countryside-alliance-awards",
            "resources/news/meet-the-champions-of-the-ca-awards")], None, "Speciality food"),
    # 2026-12-31: Great Cornish Food Store (Truro) supplier pages, by supplier type (public, robots.txt allows;
    # each supplier links its own site). Homewares and horticulture types left out; the food check applies.
    "Great Cornish Food Store suppliers": (
        ["https://greatcornishfood.co.uk/great-cornish-food-store/suppliers/"] +
        [f"https://greatcornishfood.co.uk/supplier-type/{t}/{p}" for t in (
            "artisan-bread-confectionary", "beers-wines-spirits-soft-drinks", "deli", "eggs-diary-products-deserts",
            "food-drink-horticulture", "meat-charcuterie-fish", "store-cupboard-freezer-pantry-items",
            "vegetables-fruits-salads") for p in ("", "page/2/")], None, "Speciality food"),
    # 2027-01-01: Fabulous Farm Shops (independent UK farm shop guide; robots.txt disallows only /wp-admin/): its UK
    # producers directory, county producer pages and county farm shop pages, each linking the producer's or farm
    # shop's own site. The pages also carry adverts (trade shows, campervan stopovers, a charity, Great Taste's
    # publisher), dropped by FFS_ADS; the listing food check applies to every link.
    "Fabulous Farm Shops producers and farm shops": (
        [f"https://www.fabulousfarmshops.co.uk/{p}/" for p in FFS_PAGES], None, "Speciality food"),
}
AWARD_SRC = {"Scottish Gin Awards winners", "Scottish Beer Awards winners", "Scottish Whisky Awards winners"}
# award pages whose winners are not all food: sponsor filter as AWARD_SRC, plus the food check (MIXED)
AWARD_MIXED = {"Countryside Alliance Awards finalists and champions"}
# award pages also link their sponsors (banks, lawyers, printers, packaging, glass, casks, logistics, software),
# the organiser's other awards, trade bodies, media and venues: none of these is a drinks brand
AWARD_SPONSOR = re.compile(
    r"kdmedia|awards\.|beer-matters|in-drinks|indrinkscatalyst|mtcmedia|barrprinters|blackadders|blueparrot|"
    r"brucestevenson|campbelldallas|cara-online|eastern-info|cornexchange|flavourly|foodies|forthports|heyit\.|"
    r"inspirited|kimia|macfarlanelabels|macroberts|mclarenpackaging|mediaspark|onesquare|orbgroup|orbvm|solenis|"
    r"solid-liquids|craftsmancompany|tltsolicitors|vetroelite|wolffedesign|avanisolutions|certuss|^close|"
    r"ekeg|kegstar|konvoykegs|ssvlimited|thompsonhunter|tbas\.scot|anchorpoint|caskandstillmagazine|catalyst-erp|"
    r"coopersoftware|dailybusiness|dentons|distillerysupplies|dramscotland|erben|glencairn|greatdrams|ha-usedbarrel|"
    r"^ha\.group|hillebrand|hotelscotland|kuehne-nagel|master-distiller|michaellaird|saverglass|scottgroupltd|"
    r"scottishnews|shawbrook|^sw\.co\.uk|winter-company|scotchwhiskyexperience|scotlandfoodanddrink|distillers\.scot|"
    r"ginsociety|^scottishgin\.com|in-whisky|whiskysouls|localheros|rankincork|bensoc|visionevents|geraldos|"
    r"cromlix|nts\.org|summerhall|google\.|independentstave|ownlabel|bairds-malt|core-beverage|brewersselect|"
    r"thecitrologist|\.london$|donorbox|ruralreset|research\.net|littlechefsbigchefs", re.I)
KITCHEN_SRC = {"Bira cookshop suppliers"}
MIXED = {"Bira cookshop suppliers", "Appetite for Angus members", "British Frozen Food Federation members", "NI Food & Drink Association members", "Caffe Culture Show exhibitors",
         "Chilled Food Association members", "Visit Lancashire business directory", "Visit Worcestershire business directory", "Made in Cumbria",
         "Speciality Food Magazine directory", "Happerley members", "Surrey Hills Enterprises", "Made in Britain members", "Dumfries & Galloway Food & Drink", "Scottish Food Guide",
         "Chatsworth Country Fair stands", "Royal Cornwall Show trade stands",
         "Countryside Alliance Awards finalists and champions"}
# listing sources whose links are product brands of any kind (lifestyle): no food-word check; services are
# still dropped at write time (uk_brands.is_service)
LIFESTYLE = {"Make It British best-of-british", "Make It British accelerator brands", "Free From Skincare Awards finalists",
             "UKFT members", "Artisan Founder brand directory", "Undiscovered Scotland links",
             "Burghley Horse Trials exhibitors", "Folksy maker shops", "Top Drawer brands", "Find a Maker", "Cockpit Studios makers",
             "Design Nation", "Craft NI directory", "Ceramic Art London", "Handmade in Britain fairs", "Spirit of Christmas Fair brands", "Love From Scotland gift guide", "Positive Luxury brands", "Bath Christmas Market stallholders",
             "From Britain With Love makers", "Compassionate Shopping Guide brands",
             "Contemporary Glass Society artists", "Goldsmiths' Centre craftspeople", "Country & Town House good brands",
             "Leaping Bunny brands", "PETA cruelty-free brands (UK)", "Heritage Crafts makers", "Anglian Potters members",
             "Crafty Fox Market makers", "BABA blacksmiths",
             "Cumbria Crafts exhibitors", "Camden Market shops and food", "Covent Garden brand directory",
             "Winchester Cathedral Christmas Market", "Leeds Corn Exchange shops", "Fargo Village tenants"}
SKIP = re.compile(FFS_ADS + r"|uservoice|youtu\.be|ticketsrv|showingscene|eepurl|polymediapr|videojs|goodsixty|storyblok|weibo|holstandrews|flyfullcircle|harri\.com|webflow|peta\.org|sqspcdn|bigbarn|chocolateawards|datatables|\bcdn\.|linktr\.ee|folksy|hartleysaccountants|asp\.events|reg\.buzz|swapcard|hyve|clarion|farmfirst|lovebritishfood|fooddrinkdevon|destination-vouchers|fliphtml5|issuu|hampshirefare|happerley|hs-scripts|hsforms|vogue\.|tesco|sainsbury|asda\.|morrisons|waitrose|aldi\.|lidl\.|ocado|marksandspencer|awin1?\.|what3words|"
                  r"waze\.|surveysolutions|makeitbritish|manufacturingmadeeasy|hiddencuriosities|gov\.uk|nhs\.uk|wikipedia|wikimedia|wikidata|mediawiki|gmpg\.org|ogp\.me|purl\.org|rdfs\.org|facebook|instagram|twitter|x\.com|linkedin|youtube|tiktok|pinterest|google|apple\.com|"
                  r"wordpress|wp\.com|gravatar|w3\.org|schema\.org|jquery|cloudflare|gstatic|typekit|fontawesome|"
                  r"bootstrap|cookie|onetrust|hubspot|mailchimp|eventbrite|amazon|ebay|etsy|tripadvisor|yelp|"
                  r"shopify\.com|squarespace\.com|wix\.com|vimeo|spotify|whatsapp|paypal|stripe|trustpilot|"
                  r"gov\.uk|nhs\.uk|bbc\.|issuu|flickr|tumblr|ticketmaster|sentry|doubleclick|addthis|sharethis|"
                  r"pages\.dev|roasterlist|sussexfoodanddrink|destination-vouchers|recaptcha|maps\.|openstreetmap|mapbox|unpkg|jsdelivr", re.I)
# 2026-12-30: honest tool User-Agent (was a browser one, which can slip past bot blocks; never work around a block)
UA = {"User-Agent": "foodcontacts-research/1.0"}
DONE = os.path.join(ub.CACHE, "dir_done.json")


FOOD_NAME = re.compile(r"butcher|coffee|kitchen\b|champagne|wine|farm|crepe|brew|bake|cheese|\bgin\b|choc|cake|"
                       r"honey|preserve|dairy|orchard|distill|cider|deli\b|catering|tea\b|spice|sauce", re.I)


def is_food(dom, title):
    if re.search(r"kitchens\b|design|nutritionist|nutrition\b|account|solicitor|law\b|estate|riding|garden ?centre|"
                 r"tanner|self[ -]?catering|accommodation|skincare|flowers?by|florist|community orchard|"
                 # 2027-01-01: Fabulous Farm Shops listed Home County Co. (county-themed candles and diffusers)
                 r"candles?\b|home fragrances?|reed diffusers?", dom + " " + title, re.I):
        return False
    return bool(re.search(uk_cc.HOST_WORDS, dom) or uk_cc.FOOD_PAGE.search(title) or FOOD_NAME.search(dom + " " + title))


def fetch(url):
    if "wikidata.org" in url:  # Wikimedia robot policy: an honest tool User-Agent, not a browser one
        return http.get(url, timeout=120, headers={"User-Agent": "foodcontacts-research/1.0"}, max_bytes=20_000_000)
    try:
        return http.get(url, timeout=25, headers=UA)
    except TypeError:
        return http.get(url, timeout=25)


def ext_links(page, base):
    host = ub.domain(base)
    page = page.replace('\\"', '"').replace("\\/", "/")
    page = re.sub(r"[^\s\"']*referrer\.asp\?web=([^\s\"'&]+)", lambda m: urllib.parse.unquote(m.group(1)), page)
    out = []
    for u in re.findall(r'(?:href=|"link"\s*:\s*|"url"\s*:\s*|"website"\s*:\s*|"value"\s*:\s*)["\']?(https?:\\?/\\?/[^"\'\s<>]+)', page):
        u = u.replace("\\/", "/")
        d = ub.domain(u)
        if d and d != host and not d.endswith("." + host) and not SKIP.search(d) and "." in d:
            out.append(u)
    return list(dict.fromkeys(out))


def special(kind, seeds):
    """Sources that need their own reader: [(site url, label, '', [])]."""
    out = []
    if kind == "pdf":
        import subprocess, tempfile, urllib.request
        for s in seeds:
            try:
                req = urllib.request.Request(s, headers=UA)
                with urllib.request.urlopen(req, timeout=120) as r, tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                    f.write(r.read(40_000_000))
                    f.flush()
                    text = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True,
                                          timeout=120).stdout
            except Exception:  # noqa: BLE001
                continue
            for d in sorted(set(re.findall(r"(?:https?://)?(?:www\.)?([a-z0-9][a-z0-9-]+(?:\.[a-z0-9-]+)*\."
                                           r"(?:co\.uk|uk|com|co|org\.uk|net|scot|wales|london|ie|shop|store))\b",
                                           text.lower()))):
                if not SKIP.search(d) and not re.search(r"investni|chatsworth|nidirect|ukrl|gs1", d):
                    lab = ""
                    out.append(("https://" + d + "/", lab, s, [e for e in emails.extract_emails(text)
                                                                if e.lower().endswith("@" + d)]))
        return out
    for s in seeds:
        try:
            final, page = http.get(s, timeout=120, max_bytes=30_000_000)
        except Exception:  # noqa: BLE001
            continue
        if kind == "ofn":  # producer JSON embedded in the page
            page = page.replace('\\"', '"')
            for m in re.finditer(r'"website":"([^"]{4,})"', page):
                w = m.group(1).strip()
                if "." not in w:
                    continue
                nm = re.findall(r'"name":"([^"]+)"', page[max(0, m.start() - 3000):m.start()])
                out.append(((w if w.startswith("http") else "https://" + w), nm[-1] if nm else "", "", []))
        elif kind == "realbread":  # map markers, then each bakery's entry page holds its website
            ids = re.findall(r'outlet_id="(\d+)"[^>]*outlet_name="([^"]*)"', page)
            def one(x):
                try:
                    f, p = fetch(f"https://www.sustainweb.org/processors/realbreadEntry.php?outlet_id={x[0]}")
                except Exception:  # noqa: BLE001
                    return None
                links = [u for u in ext_links(p, f) if "sustainweb" not in u]
                return (links[0], htmlmod.unescape(htmlmod.unescape(x[1])), "", emails.extract_emails(p)) if links else None
            with cf.ThreadPoolExecutor(4) as ex:
                out += [r for r in ex.map(one, ids) if r]
        elif kind == "asp":  # asp.events fairs: exhibitor profiles open as XHR modals
            base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(final))
            slugs = sorted({x for x in re.findall(r"exhibitors/([a-z0-9-]+)", page) if not x.endswith("logo")})
            def one(slug):
                try:
                    f, p = http.get(f"{base}/exhibitors/{slug}", timeout=25,
                                    headers=dict(UA, **{"X-Requested-With": "XMLHttpRequest"}))
                except Exception:  # noqa: BLE001
                    return None
                links = ext_links(p, base)
                t = re.search(r"<h[12][^>]*>(.*?)</h[12]>", p, re.S)
                return (links[0], re.sub(r"<[^>]+>|\s+", " ", t.group(1)).strip() if t else "", "",
                        emails.extract_emails(p)) if links else None
            with cf.ThreadPoolExecutor(2) as ex:
                out += [r for r in ex.map(one, slugs) if r]
        elif kind == "domains":  # one page naming every brand's domain
            for d in sorted(set(re.findall(r"(?:https?://)?(?:www\.)?([a-z0-9][a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:co\.uk|uk|com|beer|co|org\.uk|net|scot|wales|london|pub))\b", page))):
                if not SKIP.search(d) and "indiebeer" not in d and "siba" not in d:
                    out.append(("https://" + d + "/", "", "", []))
    return out


def prof_match(prof, url):
    """Profile-page pattern against the link's path, or path plus query for directories with ?id= profiles."""
    u = urllib.parse.urlparse(url)
    return bool(re.search(prof, u.path) or (u.query and re.search(prof, u.path + "?" + u.query)))


def candidates(name, seeds, prof):
    """[(brand site url, label, profile page url or '', emails on profile)]"""
    if prof and prof.startswith("fn:"):
        return special(prof[3:], seeds)
    if prof and prof.startswith("sub:"):  # an index of listing pages: each sub-page carries brand links
        subs = []
        for s in seeds:
            try:
                final, page = fetch(s)
            except Exception:  # noqa: BLE001
                continue
            subs += [urllib.parse.urljoin(final, h) for h in re.findall(r'href="([^"#]+)"', page)
                     if re.search(prof[4:], urllib.parse.urlparse(urllib.parse.urljoin(final, h)).path)]
        return candidates(prof, list(dict.fromkeys(subs)), None)
    out, profiles = [], []
    if prof in ("wp:", "direct:"):  # WordPress REST lists (each item's "link" is a profile page) / profile URLs
        for s in seeds:
            if prof == "direct:":
                profiles.append(s)
                continue
            try:
                items = json.loads(fetch(s)[1])
            except Exception:  # noqa: BLE001
                continue
            profiles += [x["link"] for x in items if isinstance(x, dict) and x.get("link")] if isinstance(items, list) else []
        seeds = []
    for s in seeds:
        try:
            final, page = fetch(s)
        except Exception:  # noqa: BLE001
            continue
        if s.endswith(".xml"):
            locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", page)
            subs = [l for l in locs if l.endswith(".xml")]
            for sub in subs[:40]:
                try:
                    locs += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", fetch(sub)[1])
                except Exception:  # noqa: BLE001
                    pass
            if prof and prof.startswith("list:"):
                for l in [l for l in locs if prof[5:] in l][:1000]:
                    try:
                        f2, pg = fetch(l)
                        out += [(u, "", l, []) for u in ext_links(pg, f2)]
                    except Exception:  # noqa: BLE001
                        pass
                continue
            profiles += [l for l in locs if prof and re.search(prof, urllib.parse.urlparse(l).path)]
        elif prof:
            profiles += [urllib.parse.urljoin(final, h) for h in re.findall(r'href="([^"#]+)"', page)
                         if prof_match(prof, urllib.parse.urljoin(final, htmlmod.unescape(h)))]
        else:
            out += [(u, "", s, []) for u in ext_links(page, final)]
    profiles = list(dict.fromkeys(profiles))

    def prof_page(p):
        try:
            final, page = fetch(p)
        except Exception:  # noqa: BLE001
            return None
        links = ext_links(page, final)
        if not links:
            return None
        t = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S) or re.search(r"<title[^>]*>(.*?)</title>", page, re.S)
        label = re.sub(r"<[^>]+>|\s+", " ", t.group(1)).strip() if t else ""
        label = re.split(r"\s+[|\-–]\s+", label)[0]
        label = re.sub(r"\s+is\s+(cruelty-free|vegan)\b.*$", "", label, flags=re.I)
        label = re.sub(r"^(meet the member|member|producer|trader|exhibitor)s?:\s*", "", label, flags=re.I)
        if name.lower().startswith(label.lower().removeprefix("the ")[:12]) and len(label) > 3:
            label = ""  # the directory's own name, not the brand's
        if re.search(r"^brand detail$|^company detail$|^exhibitors?$|^traders?$|^shops?$|^tenants?$|^members?$|^member directory$|^producers?$", label, re.I):
            label = ""  # generic profile heading: the brand site's own title names it
        if re.search(r"insert/edit|^edit link$|^menu$|^home$", label, re.I):
            t = re.search(r"<title[^>]*>(.*?)</title>", page, re.S)
            label = re.split(r"\s+[|\-–]\s+", re.sub(r"<[^>]+>|\s+", " ", t.group(1)).strip())[0] if t else ""
        words = [w for w in re.findall(r"[a-z]{4,}", label.lower()) if w not in ("farm", "shop", "company", "limited")]
        best = next((u for u in links if any(w in ub.domain(u) for w in words)), None)
        if not best and words and re.search(r"digital|design|web|creative|media|agency|accountant|solicitor|"
                                            r"marketing|studio", ub.domain(links[0])):
            return None  # only a site-credit link: no brand website on this profile
        return best or links[0], label, p, emails.extract_emails(page)

    with cf.ThreadPoolExecutor(8) as ex:
        out += [r for r in ex.map(prof_page, profiles) if r]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-minutes", type=float, default=100)
    ap.add_argument("--round-size", type=int, default=150)
    a = ap.parse_args()
    t0 = time.time()
    mx = validate.MXChecker(os.path.join(ub.CACHE, "mx.jsonl"))
    em_known, dom_known = ub.known()
    done = json.load(open(DONE)) if os.path.exists(DONE) else {"sources": [], "domains": []}
    dom_done = set(done["domains"])
    pending = os.path.join(ub.CACHE, "dir_pending.jsonl")
    batch = [json.loads(l) for l in open(pending)] if os.path.exists(pending) else []
    ub.log(f"directories route: {len(set(SOURCES) - set(done['sources']))} sources to go")
    for name, (seeds, prof, cat) in SOURCES.items():
        if name in done["sources"]:
            continue
        if time.time() - t0 > a.max_minutes * 60:
            break
        cands = candidates(name, seeds, prof)
        cands = [c for c in cands if ub.domain(c[0]) not in dom_known and ub.domain(c[0]) not in dom_done]
        if name in AWARD_SRC or name in AWARD_MIXED:
            cands = [c for c in cands if not AWARD_SPONSOR.search(ub.domain(c[0]))]
        uniq = {}
        for c in cands:
            uniq.setdefault(ub.domain(c[0]), c)
        found = 0

        def work(c):
            u = urllib.parse.urlparse(c[0])
            return c, ub.crawl(f"{u.scheme}://{u.netloc}/")

        with cf.ThreadPoolExecutor(12) as ex:
            for (url, label, src, prof_emails), rec in ex.map(work, uniq.values()):
                d = ub.domain(url)
                dom_done.add(d)
                if rec["status"] != "ok" or not (rec["uk"] or d.endswith(".uk")):
                    continue
                # 2026-12-30: publisher / trade-body filter (uk_namelist, Grocery Gazette route): publishers, retailers,
                # research firms, trade bodies, charities, awards sites and .org/.gov domains are not brand sites
                if uk_namelist.GG_SKIP_LINK.search(d) or uk_namelist.GG_SKIP_LINK.search(ub.domain(rec["final"])) or \
                        uk_namelist.GG_NOT_BRAND_PAGE.search(rec.get("title") or ""):
                    continue
                kitchen = name in KITCHEN_SRC and ub.COOKWARE.search(d + " " + (label or rec.get("title") or ""))
                if name in KITCHEN_SRC and not kitchen:
                    continue  # cookshop suppliers also list DIY, garden and pet brands: cookware only
                if (not prof or name in MIXED) and name not in LIFESTYLE and name not in AWARD_SRC and not kitchen \
                        and not is_food(d, label or rec.get("title") or ""):
                    continue  # listing pages also link designers, councils and sponsors; mixed-sector directories
                srcmap = {}
                for e, purl in rec["found"]:
                    srcmap.setdefault(emails.clean(e) or "", purl)
                for e in prof_emails:
                    srcmap.setdefault(emails.clean(e) or "", src)
                good = [e for e in emails.valid_emails(list(srcmap), [url, rec["final"]])
                        if not emails.NO_OUTREACH.search(e) and e not in em_known]
                good = [e for e in sorted(dict.fromkeys(good), key=ub.rank) if mx.check(e) == "valid"]
                if not good:
                    continue
                em_known.update(good)
                dom_known.update({d, ub.domain(rec["final"])})
                brand = htmlmod.unescape(label) if label else None
                brand = brand or re.split(r"\s+[|\-–:]\s+", rec.get("title") or d)[0][:80] or d
                site = urllib.parse.urlunparse(urllib.parse.urlparse(rec["final"])._replace(query="", fragment=""))
                batch.append({"brand": brand, "website": site, "email": good[0], "other_emails": "; ".join(good[1:4]),
                              "category": cat, "city": "", "region": "", "country": "UK", "postcode": "", "phone": "",
                              "source_url": srcmap.get(good[0], rec["final"]), "found_via": f"{name} (directory)",
                              "mx": "ok", "verified_date": datetime.date.today().isoformat()})
                found += 1
                with open(pending, "a") as fh:
                    fh.write(json.dumps(batch[-1]) + "\n")
                if len(batch) >= a.round_size:
                    ub.write_round(batch, "directories")
                    batch = []
                    open(pending, "w").close()
        done["sources"].append(name)
        done["domains"] = sorted(dom_done)
        json.dump(done, open(DONE, "w"))
        ub.log(f"directory {name}: {len(uniq)} new brand sites, +{found} brands")
    if batch:
        ub.write_round(batch, "directories")
        open(pending, "w").close()


if __name__ == "__main__":
    main()
