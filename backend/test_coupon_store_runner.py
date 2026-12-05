import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse,parse_qs
from playwright.sync_api import Browser
import browser_agent
from coupon_store_runner import run_supported,hosted_total,matching_stores,coupon_component,open_checkout,stable_cart,checkout_total,source_card,follow_source_coupon,record_evidence
from playwright.sync_api import sync_playwright


SOURCE='https://www.grabon.in/themancompany-coupons/'


class SupportedStoreTests(unittest.TestCase):
    def test_source_retries_one_ignored_initial_click_and_never_closes_open_terms(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<div class="gc-box"><span data-code="COFFEE">COFFEE</span><button aria-label="Show Details" onclick="window.clicks=(window.clicks||0)+1;if(window.clicks>1){this.dataset.contentState='open';this.nextElementSibling.style.display='block'}">Show Details</button><div class="cpn-det-v2" style="display:none">Serum terms</div></div>''')
            self.assertIn('Serum terms',source_card(page,'COFFEE').inner_text())
            self.assertEqual(page.evaluate('window.clicks'),2)
            source_card(page,'COFFEE')
            self.assertEqual(page.evaluate('window.clicks'),2)
            browser.close()

    def test_source_expansion_failure_keeps_offer_identity_without_claiming_fresh_terms(self):
        from unittest.mock import Mock
        original=Browser.new_page
        def local_page(browser,*args,**kwargs):
            page=original(browser,*args,**kwargs)
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<h1>Source fixture</h1>'))
            return page
        row={'code':'GET10','claim':'Ten percent off','position':4,'distinct_position':3,'duplicate':False}
        card=Mock();card.inner_text.return_value='10% off. All users.'
        with tempfile.TemporaryDirectory() as folder:
            run=browser_agent.AgentRun('identity-fixture','Test 1 eligible coupon GET10 on '+SOURCE,'fixture','fixture','',report_path=Path(folder)/'report.json')
            with patch.object(Browser,'new_page',local_page),patch('coupon_store_runner.collect_inventory',return_value=[row]),patch('coupon_store_runner.source_card',side_effect=[card,ValueError('Expansion remained closed')]):
                run_supported(run,[SOURCE])
            self.assertEqual(run.status,'blocked')
            offer=run.offer_results[0]['offer']
            self.assertEqual(offer['coupon_code'],'GET10')
            self.assertEqual(offer['source_position'],4)
            self.assertEqual(offer['source_capture_status'],'not_yet_captured')
            self.assertNotIn('source_captured_at',offer)
            self.assertFalse(run.offer_results[0]['verification'].get('coupon_result_observed'))

    def test_missing_required_screenshot_cannot_be_marked_verified(self):
        run=browser_agent.AgentRun('missing','Check coupons','fixture','fixture','')
        def failed_capture(*args,**kwargs):run.events.append({'action':'source_offer_captured','screenshot':None})
        with patch.object(browser_agent,'_record',side_effect=failed_capture):
            with self.assertRaisesRegex(ValueError,'cannot be marked verified'):
                record_evidence(run,'Source claim',None,'source_offer_captured')

    def test_source_identity_survives_inserted_ads_and_only_clicks_selected_code(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<div class="gc-box" data-gcpn-type="Suggested"><span data-code="GET20">Another merchant</span></div><div class="gc-box"><span data-code="OTHER10">Other offer</span></div><div class="gc-box"><h2 class="title">Selected offer</h2><button aria-label="Show Details" onclick="this.dataset.contentState='open';this.parentElement.querySelector('.cpn-det-v2').style.display='block'">Show Details</button><div class="cpn-det-v2" style="display:none"><p>Full terms</p><span data-code="GET20">GET20</span><div data-inner-type="cpn-code" onclick="window.followed=this.innerText">GET20</div></div></div>''')
            card=source_card(page,'GET20')
            self.assertEqual(card.locator('.title').inner_text(),'Selected offer')
            self.assertIn('Full terms',card.inner_text())
            follow_source_coupon(page,card,'GET20')
            self.assertEqual(page.evaluate('window.followed'),'GET20')
            browser.close()

    def test_supported_runs_do_not_require_a_model_key(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(browser_agent,'ARTIFACTS_DIR',Path(folder)),patch.object(browser_agent.threading.Thread,'start'):
            report=browser_agent.start_run('Check 2 eligible coupons on '+SOURCE)
            self.assertEqual(report['provider'],'browser')
            self.assertEqual(browser_agent._RUNS[report['run_id']].api_keys,[])
            browser_agent._RUNS.pop(report['run_id'])

    def test_matching_does_not_redirect_unrelated_qa_or_ordered_audits(self):
        self.assertEqual(matching_stores('Check 2 coupons on '+SOURCE),[SOURCE])
        self.assertEqual(matching_stores('Check 2 coupons on '+SOURCE.rstrip('/')+'?utm_source=test'),[SOURCE])
        self.assertEqual(matching_stores('Check https://www.grabon.in/other-coupons/'),[])
        self.assertEqual(matching_stores('Check first 5 distinct offers in page order '+SOURCE),[])
        self.assertEqual(coupon_component('Up to 60% OFF. Extra 20% OFF using coupon')['value'],20)
        self.assertEqual(coupon_component('Up to 20% OFF. Extra 5% OFF on prepaid orders')['value'],20)

    def test_native_cart_checkout_contract_measures_frame_total_and_refuses_changed_handler(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/index.html',lambda route:route.fulfill(content_type='text/html; charset=utf-8',body='<p>1 item</p><p>₹800</p><h2>Shipping Address</h2><input id="pincode-input">'))
            page.set_content('''<input id="Drawer-quantity-1" type="number" value="1"><div><span>SUBTOTAL</span><b>Rs. 1000</b></div><button type="button" onclick="onCheckoutClick(this)">Place Order</button><script>window.gokwikSdk={};window.onCheckoutClick=()=>{if(!window.gokwikSdk)return;const f=document.createElement('iframe');f.src='https://pdp.gokwik.co/index.html';f.style='width:600px;height:400px';document.body.append(f)}</script>''')
            self.assertEqual(stable_cart(page,adapter='native_cart_hosted_checkout_v1')['total'],1000)
            frame=open_checkout(page,'native_cart_hosted_checkout_v1')
            self.assertEqual(checkout_total(frame),800)
            page.evaluate('()=>{window.onCheckoutClick=()=>{window.confirmed=true}}')
            with self.assertRaises(ValueError):open_checkout(page,'native_cart_hosted_checkout_v1')
            self.assertFalse(page.evaluate('Boolean(window.confirmed)'))
            browser.close()

    def test_cartx_quote_uses_payable_price_and_keeps_minimum_requirement(self):
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<input class="cartx-drawer-product-quantity-input" value="2"><div><span>Total Amount</span><del>₹2146</del><b>₹1198</b></div>')
            self.assertEqual(stable_cart(page,adapter='cartx_hosted_checkout_v1'),{'quantity':'2','total':1198})
            page.set_content('<p>Order Summary</p><p>2 items</p><del>₹2146</del><b>₹1198</b>')
            self.assertEqual(checkout_total(page),1198)
            self.assertEqual(coupon_component('Additional 10% OFF. Place an order worth Rs 699 or more')['minimum'],699)
            browser.close()

    def test_two_coupons_use_fresh_carts_and_verify_actual_checkout(self):
        original=Browser.new_page
        def new_page(browser,*args,**kwargs):
            page=original(browser,*args,**kwargs)
            def route(request):
                url=request.request.url
                parsed=urlparse(url)
                if 'grabon.in' in url:
                    body=''.join(f'<div class="gc-box"><h2 class="title">Sitewide extra {percent}% OFF</h2><span data-code="{code}">{code}</span><button aria-label="Show Details" onclick="this.setAttribute(\'data-content-state\',\'open\');this.parentElement.querySelector(\'.cpn-det-v2\').style.display=\'block\'">Show Details</button><div class="cpn-det-v2" style="display:none"><p>Extra {percent}% OFF on all products. All users.</p></div></div>' for code,percent in [('TMCGRAB20',20),('GET10',10)])
                elif 'pdp.gokwik.co' in url:
                    code=parse_qs(parsed.query)['code'][0]
                    total=900 if code=='GET10' else 800
                    body=f'<h1>Order Summary</h1><p>1 item</p><p>₹{total}</p><p>{code} applied</p><h2>Shipping Address</h2><input id="pincode-input" type="tel">'
                elif '/products/' in url:
                    body='<h1>Qualified product</h1><form action="/cart/add" onsubmit="event.preventDefault();location.assign(\'/cart\')"><button class="product-form__submit">Add To Cart</button></form><a href="/cart">Cart</a>'
                elif parsed.path=='/cart':
                    body='''<hosted-cart style="display:contents"></hosted-cart><script>
                      const root=document.querySelector('hosted-cart').attachShadow({mode:'open'});
                      root.innerHTML='<h2>Your Cart (1 items)</h2><input class="item-quantity" type="number" value="1"><section><input placeholder="Enter coupon code"><button id="apply">Apply</button></section><p id="result"></p><div><del>Rs. 2000</del><b id="total">Rs. 1000</b><span>Estimated Total</span></div><button id="checkout">CHECKOUT</button>';
                      root.querySelector('#apply').onclick=()=>{const code=root.querySelector('input[placeholder]').value;window.code=code;const discount=code==='GET10'?100:200;root.querySelector('#result').innerText=code+' applied Saved Rs. '+discount;root.querySelector('#total').innerText='Rs. '+(1000-discount)};
                      root.querySelector('#checkout').onclick=()=>{const frame=document.createElement('iframe');frame.src='https://pdp.gokwik.co/index.html?code='+window.code;frame.style='position:fixed;inset:0;width:700px;height:600px;background:white;z-index:100';document.body.append(frame)};
                    </script>'''
                else:body='<h1>Retailer</h1>'
                request.fulfill(content_type='text/html; charset=utf-8',body=body)
            page.route('**/*',route)
            return page
        def follow(page,card,code):
            page.goto('https://www.themancompany.com/')
            return 'Followed retailer'
        with tempfile.TemporaryDirectory() as folder:
            run=browser_agent.AgentRun('qualified-fixture','Test 2 eligible coupons on '+SOURCE,'fixture','fixture','',report_path=Path(folder)/'report.json')
            with patch.object(Browser,'new_page',new_page),patch('coupon_store_runner.follow_source_coupon',side_effect=follow):
                run_supported(run,[SOURCE])
            self.assertEqual(run.status,'completed',run.error or [(r['status'],r['blocker']) for r in run.offer_results])
            self.assertEqual(len(run.offer_results),2)
            for row,discount in zip(run.offer_results,[200,100]):
                self.assertEqual(row['offer']['before_coupon']['total'],1000)
                self.assertEqual(row['offer']['actual_discount']['value'],discount)
                self.assertTrue(row['verification']['checkout_reached'])
                self.assertFalse(row['offer']['checkout']['payment_ready'])
                self.assertTrue(row['offer']['checkout']['coupon_present'])
                self.assertEqual(row['offer']['verdict']['status'],'works_as_advertised')
            self.assertTrue((Path(folder)/'report.html').exists())
