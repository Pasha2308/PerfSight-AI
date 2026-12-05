import json
import tempfile
import unittest
from pathlib import Path
from coupon_release_check import verify_runs


class ReleaseEvidenceTests(unittest.TestCase):
    def test_duplicate_run_cannot_prove_repeatability(self):
        ident='00000000-0000-0000-0000-000000000001'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/ident).mkdir()
            (root/ident/'report.json').write_text(json.dumps({'run_id':ident,'status':'completed','test_plan':{'store_urls':['store-a','store-b']},'offer_results':[]}))
            result=verify_runs(root,[ident,ident])
            self.assertFalse(result['passed'])
            self.assertTrue(any('distinct independent' in error for error in result['errors']))
            self.assertTrue(any('fewer than two distinct tested codes' in error for error in result['errors']))

    def test_completed_label_with_missing_checkout_proof_is_not_release_ready(self):
        ids=['00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000002']
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for ident in ids:
                (root/ident).mkdir()
                (root/ident/'report.json').write_text(json.dumps({'run_id':ident,'status':'completed','test_plan':{'store_urls':['store-a','store-b']},'offer_results':[{'status':'verified','offer':{'coupon_code':'SAVE20','source_url':'store-a'},'verification':{'checkout_reached':True}}]}))
            result=verify_runs(root,ids)
            self.assertFalse(result['passed'])
            self.assertTrue(any('required workflow evidence missing' in error for error in result['errors']))
            self.assertTrue(any('missing screenshot for checkout_verified' in error for error in result['errors']))

