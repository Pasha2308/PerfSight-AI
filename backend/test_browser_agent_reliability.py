"""Focused regression checks for the AI-QA browser evidence boundary."""
from __future__ import annotations

import unittest
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch
from qa_workflow import build_plan, current_stage, offer_snapshot

import browser_agent
from browser_agent import AgentRun, _call_planner, _scenario_requirements, _update_verification
from playwright.sync_api import sync_playwright


def make_run(scenario: str = "Verify the coupon, product, cart flow, discount, and checkout") -> AgentRun:
    run = AgentRun("regression", scenario, "openai", "test-model", "test-key")
    run.verification_required = _scenario_requirements(scenario)
    run.verification = {name: False for name in run.verification_required}
    return run


class BrowserAgentReliabilityTests(unittest.TestCase):
    def test_icon_currency_superscript_cents_and_hidden_otp(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.set_content('<div style="opacity:0"><h2>OTP Verification</h2><input type="tel" aria-label="OTP"></div><h1>Cart</h1><p>Qty: 1</p><button>REMOVE</button><p>Order Total : <span class="netpayment">358<sup>04</sup></span></p>')
            self.assertIn('INR 358.04',browser_agent._page_text(page))
            self.assertEqual(browser_agent._credentials_needed(page),[])
            browser.close()
    def test_cart_delivery_pin_is_not_otp_and_order_total_proves_cart(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.route('**/*', lambda route: route.fulfill(content_type='text/html; charset=utf-8',body='<h1>Cart</h1><p>Login using OTP</p><input type="tel" aria-label="Delivery Pincode"><p>Baby shirt</p><p>Qty: 1</p><button>REMOVE</button><h2>Payment Information</h2><p>Order Total \u20b92959.20</p><button>LOGIN TO PLACE ORDER</button>'))
            page.goto('https://checkout.retailer.test/pay')
            self.assertEqual(browser_agent._credentials_needed(page), [])
            run = make_run()
            _update_verification(run,page,'source.test')
            self.assertTrue(run.verification['cart_reached'])
            browser.close()
    def test_direct_product_follows_cart_confirmation_without_replanning(self):
        from playwright.sync_api import Browser
        original = Browser.new_page
        def new_page(browser, *args, **kwargs):
            page = original(browser, *args, **kwargs)
            def respond(route):
                if '/product/' in route.request.url:
                    html = '''<h1>Baby shirt</h1><p>$200</p><button id="add">ADD TO CART</button><script>document.getElementById('add').onclick=function(){this.textContent='GO TO CART';this.onclick=()=>location.assign('/cart')}</script>'''
                else:
                    html = '<h1>Your Shopping Cart</h1><p>Baby shirt Quantity 1</p><p>Subtotal $200</p>'
                route.fulfill(content_type='text/html',body=html)
            page.route('**/*',respond)
            return page
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('direct-cart','Open https://retailer.test/product/shirt and add product to cart', 'openai','fixture','')
            run.report_path = Path(folder) / 'report.json'
            planner = lambda run, observation: {'action':'click','index':next(item['index'] for item in observation['controls'] if item['label']=='ADD TO CART')}
            with patch.object(Browser,'new_page',new_page), patch.object(browser_agent,'_call_planner',side_effect=planner) as model:
                browser_agent._run_thread(run)
            self.assertEqual(run.status,'completed',run.error or run.result)
            self.assertLessEqual(model.call_count,1)
            self.assertTrue(any(e['action']=='open_populated_cart' for e in run.events))
    def test_direct_restricted_offer_stops_once_and_retains_code(self):
        from playwright.sync_api import Browser
        original = Browser.new_page
        def new_page(browser, *args, **kwargs):
            page = original(browser, *args, **kwargs)
            page.route('**/*', lambda route: route.fulfill(content_type='text/html',body='<h1>New User: Flat 20% OFF</h1><p>Coupon code: SAVE20</p>'))
            return page
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('restricted','Open https://source.test/coupon-codes/12345/ and validate coupon', 'openai','fixture','')
            run.report_path = Path(folder) / 'report.json'
            with patch.object(Browser,'new_page',new_page):
                browser_agent._run_thread(run)
            self.assertEqual(run.status,'blocked')
            self.assertEqual(run.offer_evidence['coupon_code'],'SAVE20')
            self.assertEqual(sum(e['action']=='offer_skipped_by_eligibility' for e in run.events),1)
    def test_direct_retailer_product_and_cart_are_verifiable(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.route('**/*', lambda route: route.fulfill(content_type='text/html',body='<h1>Your Shopping Cart</h1><p>Baby shirt Quantity 1</p><p>Subtotal $200</p>'))
            page.goto('https://retailer.test/cart')
            run = make_run()
            run.test_plan = {'entry_kind':'retailer'}
            _update_verification(run, page, 'retailer.test')
            self.assertTrue(run.verification['retailer_opened'])
            self.assertTrue(run.verification['cart_reached'])
            browser.close()
    def test_image_product_link_beats_price_container(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.route('**/*', lambda route: route.fulfill(content_type='text/html',body='<div role="button" aria-label="Sale price RS 200">Price $200</div><a href="https://retailer.test/shirt/123/product-detail"><img alt="Baby cotton shirt" width="200" height="200"></a>'))
            page.goto('https://retailer.test/list')
            observation = browser_agent._observe(page)
            self.assertEqual(observation['controls'][0]['label'], 'Baby cotton shirt')
            browser_agent._execute_action(page, {'action':'click','index':0}, 'inspect product', observation)
            self.assertIn('product-detail', page.url)
            browser.close()

    def test_subscription_email_is_not_login(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.set_content('<nav>Login</nav><form><h2>Subscribe to our newsletter</h2><input type="email" placeholder="Enter Email"></form>')
            self.assertEqual(browser_agent._credentials_needed(page), [])
            browser.close()

    def test_email_first_login_and_quit_wait(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.set_content('<h1>Login</h1><input type="email" aria-label="Email address">')
            fields = browser_agent._credentials_needed(page)
            self.assertEqual(len(fields), 1)
            run = make_run()
            with tempfile.TemporaryDirectory() as folder:
                run.report_path = Path(folder) / 'report.json'
                run.stop_requested = True
                self.assertFalse(browser_agent._pause_for_inputs(run, page, fields, 'Sign in'))
                self.assertEqual(run.status, 'cancelled')
                self.assertIsNone(run.input_request)
            browser.close()

    def test_few_products_does_not_inflate_offer_count(self):
        self.assertEqual(build_plan('Select a few products', {})['offer_count'], 1)
        self.assertEqual(build_plan('Test a few offers', {})['offer_count'], 2)

    def test_quit_during_model_call_does_not_execute_returned_action(self):
        from playwright.sync_api import Browser
        original = Browser.new_page
        def new_page(browser, *args, **kwargs):
            page = original(browser, *args, **kwargs)
            page.route('**/*', lambda route: route.fulfill(content_type='text/html',body='<button>Continue</button>'))
            return page
        def planner(run, observation):
            run.stop_requested = True
            return {'action':'click','index':0}
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('quit-fixture','Open https://fixture.test/', 'openai','fixture','')
            run.report_path = Path(folder) / 'report.json'
            with patch.object(Browser, 'new_page', new_page), patch.object(browser_agent, '_call_planner', planner):
                browser_agent._run_thread(run)
            self.assertEqual(run.status, 'cancelled')
            self.assertFalse(any(e['action']=='click' for e in run.events))

    def test_two_offer_shopping_journey(self):
        from playwright.sync_api import Browser
        original = Browser.new_page
        def new_page(browser, *args, **kwargs):
            page = original(browser, *args, **kwargs)
            def respond(route):
                url = route.request.url
                if 'source.test/coupon-codes' in url:
                    body = '<h1>No code required</h1><p>Flat INR 300 off all products</p>'
                elif 'source.test' in url:
                    body = '<h1>Offers</h1>'
                elif '/product/' in url:
                    body = '<h1>Test shirt</h1><p>\u20b92,000</p><button>Add to cart</button>'
                else:
                    body = '<h1>Order summary Your Shopping Cart</h1><p>Test shirt Quantity 1</p><p>Subtotal \u20b92,000</p><p>Promotion applied</p><p>You saved INR 300</p><p>Order total INR 1700</p><button>Continue to payment</button>'
                route.fulfill(content_type='text/html; charset=utf-8', body=body)
            page.route('**/*', respond)
            return page
        def planner(run, observation):
            url = observation['url']
            if url == 'https://source.test/':
                return {'action':'navigate','value':f'https://source.test/coupon-codes/{12345 + len(run.offer_results)}/'}
            if 'source.test' in url:
                return {'action':'navigate','value':'https://shop.test/product/shirt'}
            if '/product/' in url:
                return {'action':'navigate','value':'https://shop.test/cart'}
            if '/cart' in url:
                return {'action':'navigate','value':'https://shop.test/checkout'}
            return {'action':'complete','result':'Cart and checkout inspected'}
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('shopping-fixture', 'Open https://source.test/ Test 2 offers. Inspect retailer product cart coupon and checkout. Verify actual discount.', 'openai', 'fixture', '')
            run.report_path = Path(folder) / 'report.json'
            with patch.object(Browser, 'new_page', new_page), patch.object(browser_agent, '_call_planner', planner):
                browser_agent._run_thread(run)
            self.assertEqual(run.status, 'completed', run.error or run.result)
            self.assertEqual(len(run.offer_results), 2)
            self.assertTrue(all(item['status']=='verified' for item in run.offer_results))
            self.assertTrue(all(item['evidence'] for item in run.offer_results))

    def test_phone_otp_resend_and_resume_through_run_loop(self):
        from playwright.sync_api import Browser
        original = Browser.new_page
        html = '''<h1>Login</h1><label>Mobile number<input type="tel"></label>
        <button id="next">Continue</button><script>
        document.getElementById('next').onclick=()=>{
          document.body.innerHTML='<h1>Enter OTP</h1><input aria-label="OTP" autocomplete="one-time-code"><button id="verify">Verify</button><button id="resend">Resend OTP</button>';
          document.getElementById('verify').onclick=()=>location.assign('/done');
          document.getElementById('resend').onclick=()=>document.getElementById('resend').textContent='Resent';
        };</script>'''
        def new_page(browser, *args, **kwargs):
            page = original(browser, *args, **kwargs)
            page.route('https://fixture.test/**', lambda route: route.fulfill(content_type='text/html', body=html if route.request.url.endswith('/login') else '<h1>Confirmed</h1>'))
            return page
        def planner(run, observation):
            if observation['url'].endswith('/done'):
                return {'action':'complete','result':'Confirmed'}
            wanted = 'Verify' if 'Enter OTP' in observation['visible_text'] else 'Continue'
            target = next(item for item in observation['controls'] if item['label'] == wanted)
            return {'action':'click','index':target['index']}
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('auth-fixture', 'Open https://fixture.test/login and inspect the confirmation', 'openai', 'fixture', '')
            run.report_path = Path(folder) / 'report.json'
            browser_agent._RUNS[run.run_id] = run
            with patch.object(Browser, 'new_page', new_page), patch.object(browser_agent, '_call_planner', planner):
                worker = threading.Thread(target=browser_agent._run_thread, args=(run,))
                worker.start()
                sent_phone = sent_resend = sent_otp = False
                deadline = time.monotonic() + 25
                while worker.is_alive() and time.monotonic() < deadline:
                    if run.status == 'needs_input' and run.input_request:
                        field = run.input_request['fields'][0]
                        if field['input_type'] == 'tel' and not sent_phone:
                            browser_agent.resume_run(run.run_id, {field['key']:'0000000000'}); sent_phone = True
                        elif field['input_type'] == 'otp' and not sent_resend:
                            browser_agent.resume_run(run.run_id, {'__action':'resend_otp'}); sent_resend = True
                        elif field['input_type'] == 'otp' and sent_resend and any(e['action']=='otp_resend_requested' for e in run.events) and not sent_otp:
                            browser_agent.resume_run(run.run_id, {field['key']:'123456'}); sent_otp = True
                    time.sleep(.05)
                if worker.is_alive() and run.status not in {'completed','failed','blocked','cancelled'}:
                    browser_agent.stop_run(run.run_id)
                worker.join(30)
                self.assertFalse(worker.is_alive(), 'Browser worker must release its session before fixture cleanup')
            browser_agent._RUNS.pop(run.run_id, None)
            self.assertEqual(run.status, 'completed', run.error or run.result)
            self.assertTrue(sent_phone and sent_resend and sent_otp)
            self.assertNotIn('123456', run.report_path.read_text(encoding='utf-8'))
    def test_long_label_and_unknown_index(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.set_content('<button>' + 'Long product label ' * 20 + '</button><button aria-label="button Share Coupon">Share</button>')
            observation = browser_agent._observe(page)
            self.assertEqual(len(observation['controls']), 1)
            self.assertTrue(browser_agent._resolve_control(page, 0, observation).count())
            with self.assertRaises(ValueError):
                browser_agent._resolve_control(page, 99, observation)
            browser.close()

    def test_finalization_is_once(self):
        run = make_run()
        browser_agent._finalize_offer(run, 'blocked', 'missing cart')
        browser_agent._finalize_offer(run, 'blocked', 'duplicate')
        self.assertEqual(len(run.offer_results), 1)

    def test_discount_caps_and_unknown_eligibility(self):
        from qa_workflow import expected_discount
        self.assertIsNone(expected_discount({'kind': 'percent', 'value': 20}, 2000))
        terms = {'kind': 'percent', 'value': 20, 'maximum': 300, 'minimum': 1000, 'eligibility_verified': True}
        self.assertEqual(expected_discount(terms, 2000), 300)
        self.assertEqual(expected_discount(terms, 500), 0)
        self.assertIsNone(expected_discount(dict(terms, up_to=True), 2000))

    def test_explicit_cart_discount_is_compared_with_capped_terms(self):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.route('**/*', lambda route: route.fulfill(content_type='text/html; charset=utf-8', body='<h1>Your Shopping Cart</h1><p>Test shirt Quantity 1</p><p>Subtotal INR 2000</p><p>Price $2000</p><p>Coupon applied SAVE</p><p>Coupon discount INR 300</p><p>Order total INR 1700</p>'))
            page.goto('https://retailer.test/cart')
            run = make_run()
            run.offer_evidence = {'coupon_submitted':True,'coupon_code':'SAVE','offer_type':'code','advertised_terms':'Flat 20% OFF all products. Minimum order INR 1000. Maximum discount INR 300.'}
            _update_verification(run, page, 'source.test')
            self.assertEqual(run.offer_evidence['calculated_expected_discount'], 300)
            self.assertTrue(run.offer_evidence['promise_met'])
            browser.close()

    def test_complete_run_loop_collects_screenshots_and_one_offer(self):
        # Real browser + real run loop; only the model and target transport are replaced.
        from playwright.sync_api import Browser
        original_new_page = Browser.new_page
        def new_page(context, *args, **kwargs):
            page = original_new_page(context, *args, **kwargs)
            page.route('https://fixture.test/**', lambda route: route.fulfill(
                content_type='text/html', body='<h1>QA confirmation</h1>'))
            return page
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('fixture', 'Open https://fixture.test/ and inspect the heading', 'openai', 'fixture', '')
            run.report_path = Path(folder) / 'report.json'
            with patch.object(Browser, 'new_page', new_page), patch.object(browser_agent, '_call_planner', return_value={'action':'complete','result':'Heading inspected'}):
                browser_agent._run_thread(run)
            self.assertEqual(run.status, 'completed', run.error or run.result)
            self.assertEqual(len(run.offer_results), 1)
            self.assertTrue(run.evidence)
            self.assertTrue(run.report_path.exists())

    def test_run_loop_rejects_model_success_on_empty_checkout(self):
        from playwright.sync_api import Browser
        original = Browser.new_page
        def new_page(browser, *args, **kwargs):
            page = original(browser, *args, **kwargs)
            page.route('https://fixture.test/**', lambda route: route.fulfill(
                content_type='text/html', body='<h1>Your cart is empty</h1>'))
            return page
        with tempfile.TemporaryDirectory() as folder:
            run = AgentRun('negative', 'Open https://fixture.test/checkout and verify the cart and checkout', 'openai', 'fixture', '')
            run.report_path = Path(folder) / 'report.json'
            with patch.object(Browser, 'new_page', new_page), patch.object(browser_agent, '_call_planner', return_value={'action':'complete','result':'Success'}):
                browser_agent._run_thread(run)
            self.assertEqual(run.status, 'blocked', run.error)
            self.assertFalse(run.verification['checkout_reached'])
            self.assertFalse(run.verification['cart_reached'])
            self.assertEqual(len(run.offer_results), 1)

    def test_plan_stages_and_offer_evidence_are_independent(self):
        requirements = {'coupon_extracted': True, 'product_selected': True, 'checkout_reached': False}
        plan = build_plan('Test 3 offers', requirements)
        self.assertEqual(plan['offer_count'], 3)
        self.assertEqual(current_stage(plan, {}), 'discover')
        self.assertEqual(current_stage(plan, {'coupon_extracted': True}), 'product')
        evidence = {'coupon_code': 'SAVE300'}
        snapshot = offer_snapshot(evidence, {}, [], 'blocked', 'No product')
        evidence['coupon_code'] = 'OTHER'
        self.assertEqual(snapshot['offer']['coupon_code'], 'SAVE300')

    def test_empty_cart_is_not_verified(self) -> None:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.route("**/*", lambda route: route.fulfill(
                status=200,
                content_type="text/html",
                body="<h1>Your cart is empty</h1><p>0 items in your cart</p>",
            ))
            page.goto("https://retailer.test/cart")
            run = make_run()
            _update_verification(run, page, "grabon.test")
            self.assertFalse(run.verification["cart_reached"])
            self.assertFalse(run.verification["checkout_reached"])
            browser.close()

    def test_non_empty_cart_and_automatic_discount_are_verified(self) -> None:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.route("**/*", lambda route: route.fulfill(
                status=200,
                content_type="text/html",
                body=(
                    "<h1>Your Shopping Cart</h1><p>Smartwatch $2,499 Quantity 1</p>"
                    "<p>Subtotal $2,499</p><p>Promotion applied. You saved INR 300</p>"
                    "<button>Checkout</button>"
                ),
            ))
            page.goto("https://retailer.test/cart")
            run = make_run()
            run.offer_evidence = {"offer_type": "automatic"}
            _update_verification(run, page, "grabon.test")
            self.assertTrue(run.verification["product_selected"])
            self.assertTrue(run.verification["cart_reached"])
            self.assertTrue(run.verification["discount_result_observed"])
            self.assertEqual(run.offer_evidence["actual_discount"]["value"], 300)
            browser.close()

    def test_malformed_planner_output_is_repaired(self) -> None:
        original = browser_agent.call_llm_json
        calls: list[str] = []

        async def fake_call(prompt: str, **_kwargs):
            calls.append(prompt)
            if len(calls) == 1:
                return {"parse_error": True, "raw_response": "not json"}
            return {"action": "scroll", "index": None, "value": "down", "reason": "inspect", "result": "", "input_prompt": ""}

        try:
            browser_agent.call_llm_json = fake_call
            run = make_run()
            action = _call_planner(run, {"url": "https://test", "title": "", "controls": [], "required_outcomes": {}, "selected_offer": {}})
            self.assertEqual(action["action"], "scroll")
            self.assertTrue(any(event["action"] == "planner_json_repair" for event in run.events))
        finally:
            browser_agent.call_llm_json = original


if __name__ == "__main__":
    unittest.main()
