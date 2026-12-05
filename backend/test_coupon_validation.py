import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import Browser
import browser_agent
from browser_agent import AgentRun


class CouponJourneyTests(unittest.TestCase):
    def test_transient_screenshot_retry_rebuilds_privacy_masks(self):
        from playwright.sync_api import sync_playwright,Error as BrowserError
        with tempfile.TemporaryDirectory() as folder,sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<h1>Login</h1><input type="tel" value="0000000000">')
            run=AgentRun('masked-retry','Check coupon','fixture','fixture','',report_path=Path(folder)/'report.json')
            screenshot=page.screenshot
            calls=[]
            def capture(**kwargs):
                calls.append(kwargs)
                self.assertTrue(kwargs['mask'])
                self.assertEqual(kwargs['mask'][0].count(),1)
                if len(calls)==1:raise BrowserError('Locator.evaluate_all: Frame was detached')
                return screenshot(**kwargs)
            with patch.object(page,'screenshot',side_effect=capture):
                browser_agent._record(run,'Observed login form',page)
            self.assertEqual(len(calls),2)
            self.assertTrue(run.events[0]['screenshot'])
            self.assertTrue((Path(folder)/'step-000.png').is_file())
            self.assertNotIn('0000000000',run.report_path.read_text())
            browser.close()

    def test_coupon_response_distinguishes_expired_code_and_conflicting_evidence(self):
        from coupon_validation import classify_coupon_response
        message='This discount code is no longer active. Try using another code.'
        self.assertEqual(classify_coupon_response([message],'BEARD10')['status'],'rejected')
        self.assertEqual(classify_coupon_response(['You saved INR 69.90 " BEARDO10 " applied'],'BEARDO10')['status'],'accepted')
        self.assertIsNone(classify_coupon_response([message],'BEARD10',[message]))
        self.assertEqual(classify_coupon_response([message,'BEARD10 applied'],'BEARD10')['status'],'ambiguous')
        self.assertIsNone(classify_coupon_response(['Invalid email address'],'BEARD10'))

    def test_collapsed_hosted_checkout_opens_manual_coupon_entry(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html; charset=utf-8',body='<p>1 item</p><p>₹1000</p><div id="panel"><button onclick="document.getElementById(\'panel\').innerHTML=\'<section><input placeholder=&quot;Coupon code&quot;><button onclick=&quot;window.applied=true&quot;>Apply</button></section>\'">View all coupons</button></div>'))
            page.set_content('<iframe src="https://pdp.gokwik.co/index.html" style="width:600px;height:400px"></iframe>')
            page.frames[1].wait_for_load_state()
            self.assertEqual(submit_coupon(page,'GET20'),'submitted')
            self.assertTrue(page.frames[1].evaluate('Boolean(window.applied)'))
            browser.close()

    def test_hosted_shadow_cart_can_submit_and_observe_coupon(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon,visible_coupon_messages
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<h1>Product marketing</h1><hosted-cart style="display:contents"></hosted-cart>')
            page.locator('hosted-cart').evaluate('''el=>{const root=el.attachShadow({mode:'open'});root.innerHTML='<div><h2>Your Cart</h2><p>Qty 1 Remove</p><p>Order Total INR 1000</p><section><input placeholder="Enter coupon code"><button>Apply</button></section><p id="result"></p><button>Checkout</button></div>';root.querySelector('button').onclick=()=>{root.querySelector('#result').innerText='Coupon SAVE20 applied'}}''')
            self.assertEqual(submit_coupon(page,'SAVE20'),'submitted')
            self.assertTrue(any('SAVE20 applied' in x for x in visible_coupon_messages(page)))
            self.assertTrue(browser_agent._page_text(page).startswith('Your Cart'))
            browser.close()

    def test_hidden_catalog_inputs_cannot_hide_cart_coupon_field(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content(''.join('<input type="hidden">' for _ in range(160))+'<section><input placeholder="Enter coupon code"><button onclick="window.applied=true">Apply</button></section>')
            self.assertEqual(submit_coupon(page,'SAVE20'),'submitted')
            self.assertTrue(page.evaluate('Boolean(window.applied)'))
            browser.close()

    def test_authenticated_cart_rebase_preserves_items_and_old_baseline(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import firstcry_cart_snapshot
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<h1>Your Cart</h1><p>Qty 1 Remove</p><p>Order total INR 3700</p><span class="productDDQty123">1</span><span class="productDDQty456">2</span>'))
            page.goto('https://checkout.firstcry.com/pay')
            run=AgentRun('rebase','Check coupon','fixture','fixture','')
            run.offer_evidence={'product':{'url':'https://www.firstcry.com/brand/shirt/123/product-detail'},'authentication_gate':'Login required','before_coupon':{'total':713.17},'baseline_cart_quantities':['1'],'cart_amounts':{'total':3700}}
            snapshot=firstcry_cart_snapshot(page)
            self.assertTrue(browser_agent._rebase_authenticated_cart(run,page,snapshot))
            self.assertEqual(run.offer_evidence['before_coupon']['total'],3700)
            self.assertEqual(run.offer_evidence['pre_login_baseline']['amounts']['total'],713.17)
            self.assertEqual(run.offer_evidence['authenticated_cart_items'],snapshot)
            self.assertEqual(firstcry_cart_snapshot(page),snapshot)
            self.assertFalse(browser_agent._rebase_authenticated_cart(run,page,snapshot))
            run.offer_evidence.pop('cart_rebased_after_auth')
            run.offer_evidence['product']['url']='https://www.firstcry.com/missing/999/product-detail'
            self.assertFalse(browser_agent._rebase_authenticated_cart(run,page,snapshot))
            browser.close()

    def test_coupon_typing_triggers_key_validation_before_apply(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<section><input placeholder="Coupon" onkeyup="document.querySelector(\'button\').disabled=this.value!==\'SAVE20\'"><button disabled onclick="window.applied=true">Apply</button></section>')
            self.assertEqual(submit_coupon(page,'SAVE20'),'submitted')
            self.assertTrue(page.evaluate('Boolean(window.applied)'))
            browser.close()

    def test_automatic_savings_ignore_nearby_upsell_price(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<h1>Your Cart</h1><p>Qty 1 Remove Subtotal INR 999</p><p>Promotion deals</p><p>Add lip balm INR 299</p><p>You are saving INR 1997 on this order</p><button>Checkout</button>'))
            page.goto('https://shop.test/cart')
            run=AgentRun('automatic','Check coupon','fixture','fixture','')
            run.offer_evidence={'offer_type':'automatic'}
            browser_agent._update_verification(run,page,'source.test')
            self.assertEqual(run.offer_evidence['merchant_reported_savings']['value'],1997)
            self.assertNotIn('actual_discount',run.offer_evidence)
            self.assertTrue(run.verification['discount_result_observed'])
            self.assertIn('automatic savings',browser_agent.verdict(run.offer_evidence)['explanation'])
            browser.close()

    def test_firstcry_css_currency_and_short_title_link_are_product_candidate(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<div style="width:300px"><a href="/brand/shirt/123/product-detail" style="display:block;height:14px">Cotton shirt</a><div class="rupee"><span class="r1">663.17</span></div></div>'))
            page.goto('https://www.firstcry.com/shirts/')
            run=AgentRun('candidate','Check coupon','fixture','fixture','')
            self.assertIn('Opened priced retailer product',browser_agent._open_retailer_product(run,page,'grabon.in'))
            self.assertTrue(page.url.endswith('/123/product-detail'))
            self.assertEqual(run.offer_evidence['product_price'],'INR 663.17')
            browser.close()

    def test_sitewide_candidate_search_uses_only_retailer_homepage_search(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import search_firstcry_candidate
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<input id="search_box" type="search" onkeydown="if(event.key===\'Enter\')window.query=this.value">'))
            page.goto('https://www.firstcry.com/')
            self.assertTrue(search_firstcry_candidate(page))
            self.assertEqual(page.evaluate('window.query'),'cotton shirt')
            page.goto('https://other.test/')
            self.assertFalse(search_firstcry_candidate(page))
            browser.close()

    def test_hosted_checkout_requires_visible_summary_and_address_form(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('https://shop.test/product/item',lambda route:route.fulfill(content_type='text/html',body='<h1>Item</h1><p>Your Cart Qty 1 Remove Order total INR 1000</p><iframe src="https://checkout.test/start" style="width:600px;height:400px"></iframe>'))
            page.route('https://checkout.test/start',lambda route:route.fulfill(content_type='text/html',body='<h1>Order Summary</h1><p>Qty 1 Order total INR 1000</p><h2>Add Delivery Address</h2><input autocomplete="postal-code">'))
            page.goto('https://shop.test/product/item')
            run=AgentRun('frame-checkout','Check coupon through checkout','fixture','fixture','')
            browser_agent._update_verification(run,page,'source.test')
            self.assertTrue(run.verification.get('checkout_reached'))
            self.assertEqual(run.offer_evidence['checkout']['stage'],'delivery_address_required')
            self.assertFalse(run.offer_evidence['checkout']['payment_ready'])
            page.locator('iframe').evaluate("el=>el.style.display='none'")
            run.verification['checkout_reached']=False
            browser_agent._update_verification(run,page,'source.test')
            self.assertFalse(run.verification['checkout_reached'])
            browser.close()

    def test_checkout_address_sheet_can_close_without_entering_address(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='''
                <h1>Order Summary</h1><section><label for="discount">Enter coupon code</label><input id="discount"><button onclick="window.applied=true">Apply</button></section>
                <div id="sheet" style="position:fixed;inset:0;background:white"><h2>Add Delivery Address</h2><input id="pincode-input" type="tel"><button class="close-button" aria-label="Close dialog" onclick="document.getElementById('sheet').remove()">X</button></div>'''))
            page.set_content('<iframe src="https://pdp.gokwik.co/index.html" style="width:600px;height:400px"></iframe>')
            frame=page.frames[1]
            frame.wait_for_load_state()
            self.assertEqual(submit_coupon(page,'SAVE20'),'submitted')
            self.assertTrue(frame.evaluate('Boolean(window.applied)'))
            self.assertEqual(frame.locator('#discount').input_value(),'SAVE20')
            browser.close()

    def test_phone_entry_triggers_key_validation_before_continue(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<h1>Login to continue</h1><input type="tel" placeholder="Enter Mobile Number" onkeyup="if(this.value.length===10)document.getElementById('continue').style.pointerEvents='auto'">
                <button id="continue" style="pointer-events:none" onclick="window.submitted=true">Continue</button>''')
            run=AgentRun('phone-events','Check coupon','fixture','fixture','',report_path=Path(folder)/'report.json')
            fields=browser_agent._credentials_needed(page)
            def provide(*args,**kwargs):
                run.pending_values={fields[0]['key']:'0000000000'}
                return True
            with patch.object(run.condition,'wait_for',side_effect=provide):
                self.assertTrue(browser_agent._pause_for_inputs(run,page,fields,'Enter mobile'))
            self.assertTrue(page.evaluate('Boolean(window.submitted)'))
            browser.close()

    def test_short_buy_get_code_captures_quantity_terms(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<div class="cpn-row"><h1>Buy Any 2 &amp; get 2 FREE</h1><p>Use this coupon at checkout:</p><p>B2G2</p></div>'))
            page.goto('https://source.test/coupon-codes/234542/')
            run=AgentRun('short-code','Check coupon','fixture','fixture','')
            browser_agent._capture_offer_evidence(run,page)
            self.assertEqual(run.offer_evidence['coupon_code'],'B2G2')
            self.assertEqual(run.offer_evidence['expected_code_discount']['required_items'],4)
            browser.close()

    def test_cart_drawer_is_not_a_product_variant_dialog(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<div role="dialog"><h2>CART (4)</h2><p>Choose a free gift. Size 200ml.</p><button onclick="window.removed=true">REMOVE</button><button onclick="window.continued=true">Continue</button></div>''')
            self.assertEqual(browser_agent._handle_required_product_dialog(page),'')
            self.assertFalse(page.evaluate('Boolean(window.removed||window.continued)'))
            page.set_content('<div role="dialog"><h2>Choose required size</h2><button onclick="window.selected=true">M</button></div>')
            self.assertIn('Selected available product option',browser_agent._handle_required_product_dialog(page))
            self.assertTrue(page.evaluate('Boolean(window.selected)'))
            browser.close()

    def test_visible_checkout_frame_accepts_code_hidden_frame_is_ignored(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon,visible_coupon_messages
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<iframe id="checkout" style="width:600px;height:350px"></iframe><iframe id="hidden" style="display:none"></iframe>')
            checkout=page.locator('#checkout').content_frame
            checkout.locator('body').evaluate("el=>el.innerHTML='<h1>Order Summary</h1><section><input placeholder=Coupon><button id=apply>Apply</button></section><p id=result></p>'")
            checkout.locator('#apply').evaluate("el=>el.onclick=()=>{document.getElementById('result').textContent='Coupon applied SAVE20'}")
            page.locator('#hidden').content_frame.locator('body').evaluate("el=>el.innerHTML='<p>Coupon OTHER99 applied</p>'")
            self.assertEqual(submit_coupon(page,'SAVE20'),'submitted')
            messages=visible_coupon_messages(page)
            self.assertTrue(any('SAVE20' in message for message in messages),messages)
            self.assertFalse(any('OTHER99' in message for message in messages),messages)
            browser.close()

    def test_coupon_icon_submit_is_scoped_away_from_delivery_pin(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<div><input placeholder="Enter pincode"><button onclick="window.pinClicked=true">Apply</button></div>
                <div class="prv-coupon-input-container"><input placeholder="Enter your coupon"><button class="prv-submit-button" onclick="window.couponClicked=true"><img alt="" src="data:,"></button></div>''')
            self.assertEqual(submit_coupon(page,'B2G2'),'submitted')
            self.assertTrue(page.evaluate('Boolean(window.couponClicked)'))
            self.assertFalse(page.evaluate('Boolean(window.pinClicked)'))
            browser.close()

    def test_coupon_launcher_ignores_overlay_covered_background_field(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<input placeholder="Background coupon">
                <div id="panel" style="position:fixed;inset:0;background:white;z-index:100">
                  <button onclick="openCoupon()">Apply Coupon</button></div>
                <script>function openCoupon(){document.getElementById('panel').innerHTML='<section><input placeholder=Coupon><button id=submit>Apply</button></section>';document.getElementById('submit').onclick=()=>{window.submissions=(window.submissions||0)+1};}</script>''')
            self.assertEqual(submit_coupon(page,'SAVE20'),'submitted')
            self.assertEqual(page.evaluate('window.submissions'),1)
            self.assertEqual(page.locator('input[placeholder="Background coupon"]').input_value(),'')
            browser.close()

    def test_cart_address_button_is_not_checkout_evidence(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<h1>Cart</h1><p>Qty 1 Remove</p><p>Order Total INR 2478.33</p><h2>Payment Information</h2><button>Add Delivery Address</button>'))
            page.goto('https://checkout.firstcry.com/pay')
            run=AgentRun('cart-check','Check coupon through checkout','fixture','fixture','')
            browser_agent._update_verification(run,page,'grabon.in')
            self.assertTrue(run.verification.get('cart_reached'))
            self.assertFalse(run.verification.get('checkout_reached',False))
            page.route('**/checkout',lambda route:route.fulfill(content_type='text/html',body='<h1>Checkout</h1><p>Order summary Qty 1</p><p>Order Total INR 2478.33</p><h2>Payment method</h2>'))
            page.goto('https://shop.test/checkout')
            browser_agent._update_verification(run,page,'grabon.in')
            self.assertTrue(run.verification.get('checkout_reached'))
            browser.close()

    def test_merchant_saved_amount_is_distinct_from_incremental_coupon_discount(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='''
                <h1>Your Shopping Cart</h1><p>Qty 1 Remove</p><div>SITE38GRB applied</div>
                <div class="cpn-saving">1220<sup>67</sup></div><p>Saved</p><p>Order total INR 2478.33</p>'''))
            page.goto('https://shop.test/cart')
            run=AgentRun('savings','Check coupon','fixture','fixture','')
            run.offer_evidence={'coupon_code':'SITE38GRB','coupon_submitted':True,'before_coupon':{'total':2959.20}}
            browser_agent._update_verification(run,page,'source.test')
            self.assertEqual(run.offer_evidence['merchant_reported_savings']['value'],1220.67)
            self.assertEqual(run.offer_evidence['observed_total_change']['reduction'],480.87)
            self.assertNotIn('actual_discount',run.offer_evidence)
            self.assertNotIn('promise_met',run.offer_evidence)
            browser.close()

    def test_split_otp_is_submitted_through_styled_action_and_masked(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<h1>Verify your OTP</h1>' + ''.join('<input type="tel" maxlength="1">' for _ in range(6)) + '<div onclick="window.verified=true">SUBMIT</div>')
            run=AgentRun('otp-submit','Check coupon','fixture','fixture','',report_path=Path(folder)/'report.json')
            run.stage_attempts={'promotion':7}
            fields=browser_agent._credentials_needed(page)
            def provide(*args,**kwargs):
                run.pending_values={fields[0]['key']:'123456'}
                return True
            with patch.object(run.condition,'wait_for',side_effect=provide):
                self.assertTrue(browser_agent._pause_for_inputs(run,page,fields,'Enter OTP'))
            self.assertTrue(page.evaluate('Boolean(window.verified)'))
            self.assertEqual(page.locator('input[data-ai-qa-sensitive="true"]').count(),6)
            self.assertEqual(run.stage_attempts,{})
            browser.close()

    def test_listing_is_not_a_selected_product_and_overlay_controls_win(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*', lambda route: route.fulfill(content_type='text/html', body='''
                <h1>Diapers</h1><p>INR 500</p>
                <button>Add to cart</button><button>Add to cart</button><button>Add to cart</button>
                <div style="position:fixed;inset:0;background:white;z-index:1000"><button>Close coupon information</button></div>'''))
            page.goto('https://shop.test/category/diapers')
            run=AgentRun('listing','Check coupon','fixture','fixture','')
            browser_agent._update_verification(run,page,'source.test')
            self.assertFalse(run.verification.get('product_selected',False))
            observation=browser_agent._observe(page)
            labels=[item.get('label','').lower() for item in observation['controls']]
            self.assertTrue(any('close coupon' in label for label in labels),labels)
            self.assertFalse(any('add to cart' in label for label in labels),labels)
            browser.close()

    def test_inventoried_offer_cannot_be_overwritten_by_detail_page(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*', lambda route: route.fulfill(content_type='text/html', body='<p>Coupon code: OTHER30</p><h1>Flat 30% OFF all products</h1>'))
            page.goto('https://source.test/coupon-codes/99999/')
            run=AgentRun('immutable','Check coupon','fixture','fixture','')
            run.offer_evidence={'source_position':2,'coupon_code':'SAVE20','advertised_terms':'Original terms'}
            browser_agent._capture_offer_evidence(run,page)
            self.assertEqual(run.offer_evidence['coupon_code'],'SAVE20')
            self.assertEqual(run.offer_evidence['advertised_terms'],'Original terms')
            browser.close()

    def test_visible_retailer_expiry_is_terminal_mismatch_evidence(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import retailer_offer_rejection, verdict
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<div role="dialog"><h2>Coupon Code Expired</h2>
                <p>Oops! This offer is no longer valid</p></div>''')
            message=retailer_offer_rejection(page)
            self.assertRegex(message.lower(),r'expired|no longer valid')
            result=verdict({'coupon_result':'expired','retailer_result':message})
            self.assertEqual(result['status'],'expired_by_retailer')
            self.assertFalse(result['cart_validation_performed'])
            browser.close()

    def test_coupon_login_notice_is_not_reported_as_submission(self):
        from playwright.sync_api import sync_playwright
        from coupon_validation import submit_coupon
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('''<section><input placeholder="Enter Coupon Code"><button id="apply">APPLY</button></section>
            <div class="aplycpn_snackbar" style="display:none"><span id="login">Login Now</span></div>
            <script>document.getElementById('apply').onclick=()=>{let n=document.querySelector('.aplycpn_snackbar');n.style.display='block';n.classList.add('goTop')};
            document.getElementById('login').onclick=()=>{document.body.innerHTML='<h1>Login</h1><input type="tel" placeholder="Mobile number">'};</script>''')
            self.assertEqual(submit_coupon(page,'SAVE20'),'authentication_required')
            self.assertEqual(browser_agent._credentials_needed(page)[0]['input_type'],'tel')
            browser.close()
    def test_conflicting_eligibility_prevents_positive_verdict(self):
        from coupon_validation import verdict
        evidence = {'coupon_result':'accepted','promise_met':True,'source_eligibility_conflict':True,
                    'expected_code_discount':{'eligibility_verified':True}}
        self.assertEqual(verdict(evidence)['status'],'inconclusive')
        evidence.pop('source_eligibility_conflict')
        evidence['source_eligibility_unresolved']=True
        self.assertEqual(verdict(evidence)['status'],'inconclusive')

    def test_source_banner_is_not_the_coupon_claim(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<p>Enjoy 15% OFF Business Plans</p><div class="cpn-row"><h1>Flat 40% OFF on clothing</h1><p>Coupon code: DWP40</p><p>Minimum order INR 2500</p></div>'))
            page.goto('https://source.test/coupon-codes/12345/')
            run=AgentRun('source-scope','Check coupon','openai','fixture','')
            browser_agent._capture_offer_evidence(run,page)
            self.assertIn('40%',run.offer_evidence['advertised_claim'])
            self.assertNotIn('15%',run.offer_evidence['advertised_terms'])
            browser.close()

    def test_spaced_log_in_mobile_form_is_detected(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.set_content('<h1>Log In/Register</h1><input type="text" placeholder="Enter Your Mobile No.">')
            self.assertEqual(browser_agent._credentials_needed(page)[0]['input_type'],'tel')
            browser.close()

    def journey(self, response, discount, expected_status='completed', auth_gate=False, merged_cart=False, buy_get=False):
        original = Browser.new_page
        def new_page(browser, *args, **kwargs):
            page = original(browser, *args, **kwargs)
            def route(request):
                url = request.request.url
                if 'source.test' in url:
                    body = '<h1>Flat 20% OFF all products</h1><p>Minimum order INR 1000. Maximum discount INR 300.</p><p>Coupon code: SAVE20</p>'
                    if buy_get:
                        body='<h1>Buy any 2 & get 2 FREE</h1><p>Coupon code: SAVE20</p>'
                elif '/login' in url:
                    body = '<h1>Log In</h1><input type="tel" placeholder="Mobile number">'
                elif '/product/' in url:
                    body = '<h1>Test shirt</h1><p>INR 2000</p><button>Add to cart</button>'
                else:
                    quantity = 2 if merged_cart and submissions else 1
                    body = f'''<h1>Your Shopping Cart</h1><p>Test shirt Qty {quantity}</p><p>Subtotal INR 2000</p>
                    <section><input placeholder="Enter Coupon Code"><button id="apply">APPLY</button></section>
                    <div id="result"></div><p id="discount"></p><p>Order total INR 2000</p>
                    <script>document.getElementById('apply').onclick=()=>{{
                    document.getElementById('result').textContent={response!r};
                    document.getElementById('discount').textContent='Coupon discount INR {discount}';}};</script>'''
                request.fulfill(content_type='text/html', body=body)
            page.route('**/*',route)
            return page
        def planner(run, observation):
            if '/login' in observation['url']:
                return {'action':'navigate','value':'https://shop.test/cart'}
            if 'source.test' in observation['url']:
                return {'action':'navigate','value':'https://shop.test/product/shirt'}
            if '/product/' in observation['url']:
                return {'action':'navigate','value':'https://shop.test/cart'}
            return {'action':'complete','result':'Observed retailer response'}
        real_submit = browser_agent.submit_coupon
        submissions = []
        def submit(page,code):
            self.assertIn('/cart',page.url,'Coupon must never be attempted on the login form')
            submissions.append(code)
            if auth_gate and len(submissions)==1:
                page.goto('https://shop.test/login')
                return 'authentication_required'
            return real_submit(page,code)
        def pause(run,page,fields,prompt):
            page.locator('input[type=tel]').fill('0000000000')
            page.goto('https://shop.test/cart')
            return True
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('coupon-fixture','Check coupon https://source.test/coupon-codes/12345/ on a retailer product and validate the discount in cart.', 'openai','fixture','')
            run.report_path = Path(folder)/'report.json'
            with patch.object(Browser,'new_page',new_page), patch.object(browser_agent,'_call_planner',planner), patch.object(browser_agent,'submit_coupon',submit), patch.object(browser_agent,'_pause_for_inputs',pause):
                browser_agent._run_thread(run)
            self.assertEqual(run.status,expected_status,run.error or run.result)
            self.assertEqual(sum(event['action']=='coupon_submitted' for event in run.events),0 if merged_cart or buy_get else 1)
            if merged_cart:
                self.assertTrue(any(event['action']=='cart_changed_during_authentication' for event in run.events))
            self.assertTrue(run.offer_results[0]['evidence'])
            return run.offer_evidence

    def test_accepted_discount_matches(self):
        self.assertEqual(self.journey('Coupon applied SAVE20',300)['verdict']['status'],'works_as_advertised')

    def test_accepted_discount_mismatch(self):
        self.assertEqual(self.journey('Coupon applied SAVE20',100)['verdict']['status'],'discount_mismatch')

    def test_rejection_is_not_overwritten_by_other_savings(self):
        evidence=self.journey('Coupon SAVE20 is not applicable',500)
        self.assertEqual(evidence['verdict']['status'],'rejected')
        self.assertEqual(evidence['actual_discount']['value'],0)

    def test_no_response_stops_without_resubmission(self):
        evidence=self.journey('Coupon processing',0,'blocked')
        self.assertEqual(evidence['verdict']['status'],'inconclusive')
        self.assertEqual(evidence['response_checks'],3)

    def test_authentication_returns_to_cart_before_coupon_retry(self):
        self.assertEqual(self.journey('Coupon applied SAVE20',300,auth_gate=True)['verdict']['status'],'works_as_advertised')

    def test_authentication_cart_merge_blocks_before_coupon_submission(self):
        evidence=self.journey('Coupon applied SAVE20',300,'blocked',auth_gate=True,merged_cart=True)
        self.assertEqual(evidence['baseline_cart_quantities'],['1'])
        self.assertNotIn('coupon_submitted',evidence)

    def test_buy_get_cannot_submit_from_one_item_cart(self):
        evidence=self.journey('Coupon applied SAVE20',300,'blocked',buy_get=True)
        self.assertEqual(evidence['required_cart_units'],4)
        self.assertEqual(evidence['observed_cart_units'],1)
        self.assertNotIn('coupon_submitted',evidence)


if __name__=='__main__':
    unittest.main()
