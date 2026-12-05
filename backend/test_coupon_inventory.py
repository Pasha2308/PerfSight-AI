import unittest
from playwright.sync_api import sync_playwright
from coupon_inventory import collect_inventory


class InventoryTests(unittest.TestCase):
    def test_suggested_other_merchant_does_not_consume_first_five_position(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<div class="gc-box"><h2 class="title">Store offer</h2><span data-code="SAVE20"></span></div><div class="gc-box" data-gcpn-type="Suggested" data-merchant="Other Store"><h2 class="title">Other offer</h2><span data-code="OTHER30"></span></div><div class="gc-box"><h2 class="title">Next store offer</h2><span data-code="NEXT40"></span></div>')
            rows=collect_inventory(page)
            self.assertTrue(rows[1]['excluded'])
            self.assertIsNone(rows[1]['distinct_position'])
            self.assertEqual(rows[2]['distinct_position'],2)
            browser.close()

    def test_no_code_offer_keeps_its_distinct_position(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<div class="gc-box"><h2 class="title">Automatic sale up to 50% OFF</h2><button>Activate offer</button></div><div class="gc-box"><h2 class="title">Code offer</h2><button data-code="SAVE20">Get code</button></div>')
            rows=collect_inventory(page)
            self.assertEqual(rows[0]['code'],'')
            self.assertEqual(rows[0]['distinct_position'],1)
            self.assertEqual(rows[1]['distinct_position'],2)
            browser.close()

    def test_page_order_and_duplicate_codes_are_preserved_without_clicks(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.set_content('''<div class="gc-box"><h2 class="title">First offer</h2><button data-code="SAVE20" onclick="window.clicked=true">Get code</button></div>
                <div class="gc-box"><h2 class="title">Duplicate offer</h2><button data-code="save20">Get code</button></div>
                <div class="gc-box"><h2 class="title">Third offer</h2><button data-code="NEXT30">Get code</button></div>''')
            rows = collect_inventory(page)
            self.assertEqual([row['position'] for row in rows], [1, 2, 3])
            self.assertEqual([row['distinct_position'] for row in rows], [1, None, 2])
            self.assertTrue(rows[1]['duplicate'])
            self.assertFalse(page.evaluate('Boolean(window.clicked)'))
            browser.close()
