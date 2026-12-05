import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
import browser_agent


class BatchTests(unittest.TestCase):
    def test_blocked_offer_is_retained_and_next_cart_is_isolated(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
            browser=p.chromium.launch()
            original=browser.new_page
            def clean_page(**kwargs):
                page=original(**kwargs)
                page.route('**/*',lambda route:route.fulfill(content_type='text/html',body='<h1>Source offers</h1>'))
                return page
            page=clean_page()
            page.goto('https://source.test/store-coupons/')
            page.context.add_cookies([{'name':'old_cart','value':'4','url':'https://source.test'}])
            run=browser_agent.AgentRun('isolated','Check 2 offers','fixture','fixture','',report_path=Path(folder)/'report.json')
            run.test_plan=browser_agent.build_plan('Check 2 offers',{})
            run.offer_evidence={'source_position':1,'coupon_code':'SAVE20','coupon_submitted':True}
            run.result='No retailer response'
            with patch.object(browser,'new_page',side_effect=clean_page):
                next_page=browser_agent._next_offer_after_blocker(run,page,browser,'https://source.test/store-coupons/')
            self.assertEqual(len(run.offer_results),1)
            self.assertEqual(run.offer_results[0]['status'],'blocked')
            self.assertEqual(run.offer_results[0]['offer']['coupon_code'],'SAVE20')
            self.assertEqual(next_page.context.cookies(),[])
            self.assertEqual(run.offer_evidence,{})
            self.assertEqual(run.status,'running')
            browser.close()

    def test_saved_waiting_run_cannot_claim_live_authentication_after_restart(self):
        ident='00000000-0000-0000-0000-000000000001'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/ident).mkdir()
            (root/ident/'report.json').write_text(json.dumps({'status':'needs_input','input_request':{'fields':[]},'evidence':['proof.png']}))
            with patch.object(browser_agent,'ARTIFACTS_DIR',root):
                report=browser_agent.get_run(ident)
            self.assertEqual(report['status'],'blocked')
            self.assertIsNone(report['input_request'])
            self.assertEqual(report['evidence'],['proof.png'])

    def test_diagnostics_without_message_do_not_break_next_store_planning(self):
        prompt = browser_agent._planner_prompt('Check coupons',
            {'url': 'https://shop.test', 'controls': [], 'text': ''},
            [{'action': 'browser_diagnostics', 'console_errors': []}])
        self.assertIn('browser_diagnostics', prompt)

    def test_two_stores_are_executed_and_aggregated(self):
        run = browser_agent.AgentRun('batch', 'Check 5 distinct offers each on https://www.grabon.in/a-coupons/ https://www.grabon.in/b-coupons/', 'fixture', 'fixture', 'secret', api_keys=['secret'])
        calls = []
        def execute(current):
            calls.append(current.scenario)
            self.assertEqual(current.public_report()['status'], 'running')
            if len(calls) == 2:
                self.assertEqual(len(current.public_report()['offer_results']), 5)
                self.assertEqual(current.public_report()['coupon_audit']['requested_rows'], 10)
            current.offer_results = [{'offer': {'source_url': str(len(calls))}} for _ in range(5)]
            current.status = 'completed'
            current.api_keys.clear()
        with patch.object(browser_agent, '_run_thread', execute):
            browser_agent._run_dispatch(run)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(run.offer_results), 10)
        self.assertEqual(run.status, 'blocked', 'Ten unproven duplicate rows must not complete the batch')
        self.assertEqual(run.api_keys, [])
        self.assertIn('b-coupons', calls[1])
