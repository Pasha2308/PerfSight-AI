"""Audit independent live coupon runs and package their reviewable evidence.

Usage: python coupon_release_check.py RUN_ID_1 RUN_ID_2
This checks the execution evidence; it never turns a rejected coupon into a pass.
"""
import csv
import hashlib
import io
import json
import math
import re
import struct
import shutil
from collections import defaultdict
from datetime import datetime,timezone
from html import escape
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from coupon_bundle import write_bundle


REQUIRED=('coupon_extracted','retailer_opened','product_selected','cart_reached','coupon_result_observed','discount_result_observed','checkout_reached')


def verify_runs(root,run_ids):
    errors=[]
    rows=[]
    reports=[]
    if len(set(run_ids))<2:errors.append('At least two distinct independent run IDs are required.')
    expected_stores=None
    for ident in run_ids:
        if not re.fullmatch(r'[a-f0-9-]{36}',ident):errors.append('Invalid run identity.');continue
        path=root/ident/'report.json'
        if not path.is_file():errors.append(f'{ident}: report missing.');continue
        report=json.loads(path.read_text(encoding='utf-8'))
        if report.get('run_id')!=ident:errors.append(f'{ident}: report identity mismatch.')
        if report.get('status')!='completed':errors.append(f'{ident}: workflow did not complete.')
        stores=set(report.get('test_plan',{}).get('store_urls',[]))
        if len(stores)<2:errors.append(f'{ident}: fewer than two stores.')
        if expected_stores is None:expected_stores=stores
        elif stores!=expected_stores:errors.append(f'{ident}: store coverage differs between runs.')
        by_store=defaultdict(set)
        for index,snapshot in enumerate(report.get('offer_results',[]),1):
            offer=snapshot.get('offer',{})
            code=offer.get('coupon_code','')
            source=offer.get('source_url','')
            label=f'{ident} / {code or index}'
            if snapshot.get('status')!='verified' or not all(snapshot.get('verification',{}).get(key) for key in REQUIRED):errors.append(label+': required workflow evidence missing.')
            if not code or not offer.get('advertised_terms') or not offer.get('source_captured_at'):errors.append(label+': source claim/code capture missing.')
            inventory=report.get('source_inventories',{}).get(source,[])
            if not any(x.get('code','').upper()==code.upper() and not x.get('excluded') for x in inventory):errors.append(label+': code not tied to the source inventory.')
            if code.upper() in by_store[source]:errors.append(label+': duplicate code within this store run.')
            by_store[source].add(code.upper())
            result=offer.get('coupon_result')
            amount=offer.get('actual_discount',{}).get('value')
            before=offer.get('cart_baseline',{})
            after=offer.get('cart_after_coupon',{})
            checkout=offer.get('checkout',{})
            if result not in {'accepted','rejected'} or not offer.get('coupon_submitted') or not offer.get('retailer_result'):errors.append(label+': exact coupon response not verified.')
            if not isinstance(amount,(int,float)) or not math.isfinite(amount) or amount<0:errors.append(label+': coupon amount not measured.')
            numeric=lambda value:isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
            if (not before or not after or before.get('quantity')!=after.get('quantity')
                    or not str(after.get('quantity','')).isdigit()
                    or not numeric(before.get('total')) or not numeric(after.get('total'))):errors.append(label+': stable before/after cart snapshots missing.')
            else:
                if numeric(amount) and abs(round(before['total']-after['total'],2)-amount)>.01:errors.append(label+': coupon saving does not reconcile with the isolated cart totals.')
                if not numeric(checkout.get('total')) or abs(checkout['total']-after['total'])>.01:errors.append(label+': checkout price does not match measured cart.')
                if checkout.get('item_count')!=int(after['quantity']):errors.append(label+': checkout quantity does not match the isolated cart.')
            if checkout.get('stage')!='delivery_address_required' or checkout.get('payment_ready') is not False:errors.append(label+': required checkout stopping point not established.')
            if result=='accepted' and (not checkout.get('coupon_present') or offer.get('verdict',{}).get('status') not in {'works_as_advertised','discount_mismatch'}):errors.append(label+': accepted coupon component/persistence unverified.')
            if result=='rejected' and amount!=0:errors.append(label+': rejected code has nonzero claimed coupon savings.')
            proof={}
            for action in ('source_offer_captured','cart_baseline_recorded','coupon_response_detected','checkout_verified'):
                events=[e for e in snapshot.get('evidence',[]) if e.get('action')==action and e.get('screenshot')]
                if not events:errors.append(label+': missing screenshot for '+action);continue
                event=events[-1]
                filename=Path(event['screenshot']).name
                image=root/ident/filename
                if not re.fullmatch(r'step-\d+\.png',filename) or not image.is_file():errors.append(label+': screenshot file missing.');continue
                data=image.read_bytes()
                if len(data)<24 or data[:8]!=b'\x89PNG\r\n\x1a\n' or min(struct.unpack('>II',data[16:24]))<100:errors.append(label+': invalid browser screenshot.');continue
                proof[action]={'path':ident+'/'+filename,'step':event.get('step'),'at':event.get('at'),'sha256':hashlib.sha256(data).hexdigest()}
            rows.append({'run_id':ident,'store':source,'code':code,'response':result,'discount_inr':amount,'before':before,'after':after,'checkout':checkout,'coupon_component_verdict':offer.get('verdict',{}).get('status'),'proof':proof})
        for store in stores:
            if len(by_store[store])<2:errors.append(f'{ident}: fewer than two distinct tested codes for {store}.')
        reports.append({'run_id':ident,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'status':report.get('status')})
    grouped=defaultdict(list)
    for row in rows:grouped[(row['store'],row['code'])].append(row)
    for (store,code),tests in grouped.items():
        if len({row['run_id'] for row in tests})<2:errors.append(f'{store} / {code}: no independent repeat.')
        if len({row['response'] for row in tests})!=1:errors.append(f'{store} / {code}: inconsistent response across repeats; review required.')
    return {'passed':not errors,'checked_at':datetime.now(timezone.utc).isoformat(),'run_ids':list(run_ids),'reports':reports,'errors':errors,'validation_count':len(rows),'store_count':len(expected_stores or []),'validations':rows,
            'scope':'Coupon-component validation and checkout delivery-address entry on the listed products/carts. Payment, prepaid-only benefits and purchases were not tested.'}


def package_runs(root,run_ids):
    result=verify_runs(root,run_ids)
    suffix=run_ids[-1][:8] if run_ids and re.fullmatch(r'[a-f0-9-]{36}',run_ids[-1]) else 'not-proven'
    target=root/('stage1-validation-'+suffix)
    target.mkdir(exist_ok=True)
    (target/'qualification.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    if not result['passed']:return target,result
    for ident in run_ids:write_bundle(root/ident/'report.json')
    for ident in run_ids:
        destination=target/ident
        destination.mkdir(exist_ok=True)
        for name in ('report.json','audit.csv','summary.json','summary.txt','report.html'):
            shutil.copy2(root/ident/name,destination/name)
        for screenshot in (root/ident).glob('step-*.png'):shutil.copy2(screenshot,destination/screenshot.name)
    stream=io.StringIO(newline='')
    writer=csv.writer(stream)
    header_written=False
    for ident in run_ids:
        rows=list(csv.reader(io.StringIO((root/ident/'audit.csv').read_text(encoding='utf-8-sig'))))
        if not header_written:writer.writerow(['Run ID']+rows[0]);header_written=True
        for row in rows[1:]:writer.writerow([ident]+row)
    (target/'combined.csv').write_text('\ufeff'+stream.getvalue(),encoding='utf-8',newline='')
    html='<html lang="en"><meta charset="utf-8"><title>PerfSight repeated two-store validation</title><style>body{font:16px/1.7 system-ui;max-width:1000px;margin:40px auto;padding:20px}li{margin:15px 0}</style><h1>Repeated two-store coupon validation</h1>'
    html+=f'<p>{result["validation_count"]} coupon tests across {result["store_count"]} stores and {len(run_ids)} independent runs passed the execution-evidence checks.</p><p>'+escape(result['scope'])+'</p><p><a href="qualification.json">Verification checks and proof hashes</a> · <a href="combined.csv">Combined CSV</a></p><ul>'
    for ident in run_ids:html+=f'<li><a href="{ident}/report.html">Open run {escape(ident)}: report, summary and screenshots</a></li>'
    html+='</ul><p>A completed QA workflow can contain a rejected coupon. See each recorded retailer response; this certificate does not declare every advertised coupon valid.</p></html>'
    (target/'index.html').write_text(html,encoding='utf-8')
    with ZipFile(target/'stage1-evidence.zip','w',ZIP_DEFLATED) as bundle:
        for name in ('qualification.json','combined.csv','index.html'):bundle.write(target/name,name)
        for ident in run_ids:
            folder=root/ident
            for name in ('report.json','audit.csv','summary.json','summary.txt','report.html'):bundle.write(folder/name,ident+'/'+name)
            for screenshot in folder.glob('step-*.png'):bundle.write(screenshot,ident+'/'+screenshot.name)
    return target,result


if __name__=='__main__':
    import sys
    if len(sys.argv)<3:raise SystemExit('Usage: python coupon_release_check.py RUN_ID_1 RUN_ID_2')
    folder,result=package_runs(Path(__file__).resolve().parent/'artifacts'/'ai-qa',sys.argv[1:])
    print(json.dumps({'passed':result['passed'],'errors':result['errors'],'output':str(folder)},indent=2))
    raise SystemExit(0 if result['passed'] else 1)
