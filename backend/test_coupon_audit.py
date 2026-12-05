import unittest
from coupon_audit import audit_summary


class AuditEvidenceTests(unittest.TestCase):
    def test_explicit_inactive_cart_response_is_not_an_agent_failure(self):
        row=audit_summary([{'offer':{'coupon_submitted':True,'retailer_rejection_kind':'inactive','verdict':{'status':'inactive_at_checkout'}},'verification':{'coupon_result_observed':True,'discount_result_observed':True}}])['rows'][0]
        self.assertEqual(row['classification'],'fails')
        row=audit_summary([{'offer':{'verdict':{'status':'inactive_at_checkout'}}}])['rows'][0]
        self.assertIsNone(row['classification'])
    def test_report_retains_distinct_monetary_observations(self):
        row=audit_summary([{'offer':{'retailer_result':'SITE38GRB applied',
            'observed_total_change':{'before':2959.2,'after':2478.33,'reduction':480.87},
            'merchant_reported_savings':{'value':1220.67}}}])['rows'][0]
        self.assertIn('480.87',row['observed_result'])
        self.assertIn('1220.67',row['observed_result'])
        self.assertIn('Attribution requires verification',row['observed_result'])
        self.assertIsNone(row['classification'])

    def test_documented_restriction_is_untestable_but_requires_review(self):
        row=audit_summary([{'status':'untestable','offer':{'app_only':True,
            'advertised_terms':'Valid only in app', 'untestable_reason':'app-only'}}])['rows'][0]
        self.assertEqual(row['classification'],'untestable')
        self.assertIn('tester review of restriction and account eligibility',row['missing'])
        failed=audit_summary([{'status':'blocked','blocker':'Network failed','offer':{}}])['rows'][0]
        self.assertIsNone(failed['classification'])

    def test_baseline_cart_screenshot_cannot_prove_coupon_outcome(self):
        row = audit_summary([{'offer': {'source_url':'https://source.test/offer',
            'cart_page_url':'https://shop.test/cart'},
            'verification':{'cart_reached':True,'coupon_result_observed':True,'discount_result_observed':True},
            'evidence':[{'url':'https://shop.test/cart','screenshot':'before.png','action':'coupon_submitted'}]}])['rows'][0]
        self.assertEqual(row['proof_candidates'],[])

    def test_partial_or_duplicate_batch_cannot_be_complete(self):
        plan = {'requested_total': 10, 'offers_per_store': 5,
                'store_urls': ['https://source.test/a', 'https://source.test/b']}
        snapshot = {'offer': {'source_url': 'https://source.test/a', 'coupon_code': 'SAVE20'}}
        result = audit_summary([snapshot] * 10, plan)
        self.assertFalse(result['batch_complete'])
        self.assertEqual(result['duplicate_rows'], 9)
        self.assertIn('https://source.test/b', result['missing_stores'])

    def test_expired_landing_page_cannot_be_submission_proof(self):
        result = audit_summary([{'offer': {'source_url': 'https://source.test/offer',
            'verdict': {'status': 'expired_by_retailer'}},
            'evidence': [{'url': 'https://shop.test/offers', 'screenshot': 'expiry.png'}]}])
        self.assertFalse(result['submission_ready'])
        self.assertFalse(result['automated_evidence_complete'])
        self.assertIsNone(result['rows'][0]['classification'])
        self.assertEqual(result['rows'][0]['proof_candidates'], [])

    def test_product_screenshot_is_not_cart_proof(self):
        row = audit_summary([{'offer': {'source_url': 'https://source.test/offer',
            'cart_page_url': 'https://shop.test/cart'}, 'verification': {'cart_reached': True},
            'evidence': [{'url': 'https://shop.test/product', 'screenshot': 'product.png'}]}])['rows'][0]
        self.assertEqual(row['proof_candidates'], [])

    def test_rejection_without_verified_eligibility_cannot_be_failure(self):
        row = audit_summary([{'offer': {'verdict': {'status': 'rejected'}}}])['rows'][0]
        self.assertIsNone(row['classification'])
