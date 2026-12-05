import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from coupon_report import evidence_summary,csv_text,html_report
from coupon_bundle import write_bundle


class EvidenceReportTests(unittest.TestCase):
    def report(self):
        return {'run_id':'fixture','status':'blocked','coupon_audit':{'rows':[]},'offer_results':[{
            'status':'blocked','blocker':'Checkout not reached',
            'offer':{'source_url':'https://www.grabon.in/store-coupons/','coupon_code':'SAVE20',
                'advertised_claim':'20% off','coupon_result':'accepted','merchant_reported_savings':{'value':500},
                'observed_total_change':{'before':2000,'after':1900,'reduction':100},
                'verdict':{'status':'inconclusive'}},
            'verification':{'coupon_result_observed':True,'discount_result_observed':True},
            'evidence':[{'step':3,'action':'coupon_result_observed','screenshot':'/api/ai-qa/artifacts/fixture/step-002.png'}]}]}

    def test_acceptance_and_combined_savings_do_not_imply_applied_discount(self):
        summary=evidence_summary(self.report())
        row=summary['rows'][0]
        self.assertEqual(row['response'],'accepted')
        self.assertEqual(row['discount_status'],'unverified')
        self.assertIsNone(row['applied_discount'])
        self.assertEqual(row['checkout_stage'],'not_verified')
        self.assertEqual(summary['observed_end_to_end_rows'],0)
        self.assertFalse(summary['goal_proven'])

    def test_csv_html_and_zip_share_the_same_observations_and_screenshot(self):
        report=self.report()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'report.json'
            path.write_text(json.dumps(report),encoding='utf-8')
            (Path(folder)/'step-002.png').write_bytes(b'fixture')
            write_bundle(path)
            with ZipFile(Path(folder)/'coupon-audit.zip') as bundle:
                self.assertEqual(bundle.read('audit.csv'),(Path(folder)/'audit.csv').read_bytes())
                self.assertIn('step-002.png',bundle.namelist())
                self.assertIn('summary.json',bundle.namelist())
                self.assertIn('step-002.png',bundle.read('report.html').decode())
            rows=list(csv.reader(io.StringIO((Path(folder)/'audit.csv').read_text(encoding='utf-8-sig'))))
            self.assertEqual(rows[1][5],'accepted')
            self.assertEqual(rows[1][7],'unverified')

    def test_untrusted_retailer_text_cannot_become_html_or_csv_formula(self):
        report=self.report()
        report['offer_results'][0]['offer']['advertised_claim']='<script>alert(1)</script>'
        report['offer_results'][0]['offer']['coupon_code']='=HYPERLINK("bad")'
        summary=evidence_summary(report)
        self.assertNotIn('<script>',html_report(report,summary))
        self.assertIn('&lt;script&gt;',html_report(report,summary))
        row=list(csv.reader(io.StringIO(csv_text(summary).lstrip('\ufeff'))))[1]
        self.assertTrue(row[3].startswith("'="))

