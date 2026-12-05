"""Render coupon observations without asking a language model to invent conclusions.

Every exported statement is selected from structured observations. Retailer text
is quoted as untrusted data; acceptance, monetary application and offer validity
remain separate states.
"""
import csv
import io
from html import escape
from pathlib import PurePosixPath
from urllib.parse import urlparse


def evidence_summary(report):
    rows=[]
    for index,snapshot in enumerate(report.get('offer_results',[]),1):
        offer=snapshot.get('offer',{})
        verified=snapshot.get('verification',{})
        result=offer.get('coupon_result')
        response=(result if result in {'accepted','rejected','expired'} and verified.get('coupon_result_observed') else
                  'automatic_savings_observed' if result=='automatic discount observed' and verified.get('coupon_result_observed') else 'unverified')
        actual=offer.get('actual_discount')
        attributed=bool(actual is not None and verified.get('discount_result_observed') and
                        not offer.get('comparison_status','').startswith('unverified') and response in {'accepted','rejected'})
        checkout=offer.get('checkout',{})
        checkout_stage=checkout.get('stage','observed_stage_unspecified') if verified.get('checkout_reached') else 'not_verified'
        verdict=offer.get('verdict',{}).get('status','inconclusive')
        screenshots=[dict(id=f'O{index}-E{e.get("step")}',step=e.get('step'),at=e.get('at'),action=e.get('action'),url=e.get('url'),screenshot=e['screenshot'])
                     for e in snapshot.get('evidence',[]) if e.get('screenshot')]
        store=offer.get('merchant_name') or urlparse(offer.get('source_url','')).path.strip('/').removesuffix('-coupons')
        row={'id':f'O{index}','store':store,
             'source_url':offer.get('source_url',''),'code':offer.get('coupon_code',''),
             'product_url':offer.get('product',{}).get('url',''),
             'checkout_url':checkout.get('frame_url') or checkout.get('url',''),
             'advertised':offer.get('advertised_claim',''),'terms':offer.get('advertised_terms',''),
             'response':response,'retailer_message':offer.get('retailer_result',''),
             'applied_discount':actual if attributed else None,
             'discount_status':'measured' if attributed else 'unverified',
             'merchant_reported_savings':offer.get('merchant_reported_savings'),
             'before':offer.get('before_coupon',{}),'after':offer.get('cart_amounts',{}),
             'observed_total_change':offer.get('observed_total_change'),
             'cart_scope':offer.get('cart_scope_note',''),'checkout_stage':checkout_stage,
             'execution_status':snapshot.get('status','unverified'),'validity':verdict,
             'blocker':snapshot.get('blocker') or offer.get('untestable_reason',''),
             'limitations':' '.join(filter(None,[offer.get('comparison_status') or offer.get('verdict',{}).get('explanation',''),offer.get('comparison_scope')])),
             'evidence':screenshots}
        rows.append(row)
    completed=[r for r in rows if r['response'] in {'accepted','rejected'} and r['discount_status']=='measured' and r['checkout_stage']!='not_verified']
    lines=[f"Recorded {len(rows)} offer(s). {len(completed)} have a recorded coupon response, measured discount outcome and checkout observation."]
    for row in rows:
        text=f"[{row['id']}] {row['store']} / {row['code'] or 'no code'}: response {row['response'].replace('_',' ')}; discount {row['discount_status']}; checkout {row['checkout_stage'].replace('_',' ')}; coupon component {row['validity'].replace('_',' ')}."
        if row['applied_discount'] is not None:
            amount=row['applied_discount']
            text+=f" Measured coupon saving: {amount['value']}%." if amount.get('kind')=='percent' else f" Measured coupon saving: INR {amount['value']:.2f}."
        if row['response']=='rejected' and row['retailer_message']:text+=' Retailer: '+row['retailer_message']
        if row['blocker']:text+=' Blocker: '+row['blocker']
        lines.append(text)
    return {'method':'structured_observations','model_generated':False,
            'explanation':'Summary rendered from the AI QA agent evidence ledger. No free-form model claims are used.',
            'rows':rows,'observed_end_to_end_rows':len(completed),'statements':lines,
            'goal_proven':False,'goal_assessment_scope':'This single run alone; repeated-run evidence is assessed separately.',
            'limitations':['A recorded row is not a completed coupon test.','Accepted code does not by itself prove the advertised discount.','Cart-total changes and combined merchant savings are not automatically coupon savings.','These files do not prove repeated success across two stores.']}


HEADERS=['Observation','Store','Source URL','Code','Advertised','Retailer response','Retailer message','Discount status','Coupon discount','Checkout stage','Coupon component validity','Execution status','Blocker','Cart scope','Limitations','Before total INR','After total INR','Observed total reduction INR (not attribution)','Merchant combined savings INR','Primary screenshot URL','Portable screenshot files','Source screenshot URL','Checkout screenshot URL','Measured coupon discount INR']


def csv_text(summary):
    stream=io.StringIO(newline='')
    writer=csv.writer(stream)
    writer.writerow(HEADERS)
    def safe(value):
        text='' if value is None else str(value)
        return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text
    for row in summary['rows']:
        amount=row['applied_discount']
        discount='' if amount is None else f"{amount.get('currency','')} {amount.get('value')} ({amount.get('kind')})"
        links=' | '.join(f"{e['id']}: {PurePosixPath(e['screenshot']).name}" for e in row['evidence'])
        def screenshot_url(actions):
            candidates=[proof for proof in row['evidence'] if proof['action'] in actions and proof.get('available') is not False]
            if not candidates:return ''
            path=candidates[-1]['screenshot']
            return 'http://127.0.0.1:8000'+path if path.startswith('/api/ai-qa/artifacts/') else ''
        primary=screenshot_url({'coupon_response_detected'}) or screenshot_url({'coupon_result_observed','offer_verified'})
        change=row.get('observed_total_change') or {}
        savings=row.get('merchant_reported_savings') or {}
        numeric_discount=amount.get('value') if amount is not None and amount.get('kind')=='fixed' and amount.get('currency','INR')=='INR' else None
        writer.writerow([safe(value) for value in [row['id'],row['store'],row['source_url'],row['code'],row['advertised'],row['response'],row['retailer_message'],row['discount_status'],discount,row['checkout_stage'],row['validity'],row['execution_status'],row['blocker'],row['cart_scope'],row['limitations'],row['before'].get('total'),row['after'].get('total'),change.get('reduction'),savings.get('value'),primary,links,screenshot_url({'source_offer_captured'}),screenshot_url({'checkout_verified'}),numeric_discount]])
    return '\ufeff'+stream.getvalue()


def html_report(report,summary):
    e=lambda value:escape(str(value if value is not None else ''))
    parts=['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>PerfSight coupon evidence report</title>',
           '<style>body{font:15px/1.6 system-ui,sans-serif;max-width:1100px;margin:32px auto;padding:0 20px;color:#182333;background:#f5f7fa}article{background:white;border:1px solid #d5dce5;border-radius:12px;padding:24px;margin:24px 0}dt{font-weight:700}dd{margin:0 0 12px;white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%;border:1px solid #d5dce5}summary{cursor:pointer}a{color:#205ac5}small{color:#526277}h1{line-height:1.2}</style>',
           '<h1>PerfSight coupon evidence report</h1>',f'<p>Run {e(report.get("run_id"))} · {e(report.get("started_at"))} · execution {e(report.get("status"))}</p>',
           '<p><a href="audit.csv">Download CSV</a> · <a href="report.json">Raw observations</a> · <a href="summary.json">Structured summary</a></p>',
           '<h2>Evidence-based summary</h2><p>Generated from recorded AI QA observations; conclusions are kept separate from retailer claims.</p><ul>']
    parts.extend('<li>'+e(line)+'</li>' for line in summary['statements'])
    parts.append('</ul><p>'+e(' '.join(summary['limitations']))+'</p>')
    for row in summary['rows']:
        parts.append(f'<article id="{row["id"]}"><h2>{e(row["id"])} · {e(row["store"])} · {e(row["code"] or "No code")}</h2><dl>')
        for label,key in [('Source offer','source_url'),('Tested product','product_url'),('Checkout surface','checkout_url')]:
            url=row[key]
            if urlparse(url).scheme in {'http','https'}:
                parts.append(f'<dt>{label}</dt><dd><a href="{e(url)}" target="_blank" rel="noreferrer">{e(url)}</a></dd>')
        for label,key in [('Advertised','advertised'),('Retailer response','response'),('Retailer message','retailer_message'),('Coupon discount measurement','discount_status'),('Checkout stage','checkout_stage'),('Tested coupon component','validity'),('Execution','execution_status'),('Blocker','blocker'),('Cart scope','cart_scope'),('Unverified / limitations','limitations')]:
            value=row[key]
            if key in {'response','discount_status','checkout_stage','validity','execution_status'}:value=value.replace('_',' ')
            parts.append(f'<dt>{label}</dt><dd>{e(value)}</dd>')
        for label,value in [('Measured coupon discount',row['applied_discount']),('Before coupon cart amounts',row['before']),('After coupon cart amounts',row['after']),('Observed total change (attribution not implied)',row['observed_total_change']),('Retailer combined savings (may include markdowns)',row['merchant_reported_savings'])]:
            if value:
                if 'before' in value and 'after' in value:
                    display=f"INR {value['before']:.2f} → INR {value['after']:.2f}; observed reduction INR {value['reduction']:.2f}"
                elif 'total' in value:display=f"INR {value['total']:.2f}"
                elif 'value' in value:display=f"{value['value']}%" if value.get('kind')=='percent' else f"INR {value['value']:.2f}"
                else:display=str(value)
                parts.append(f'<dt>{label}</dt><dd>{e(display)}</dd>')
        parts.append('</dl><details><summary>Captured source terms</summary><p>'+e(row['terms'])+'</p></details><details><summary>Recorded screenshots ('+str(len(row['evidence']))+')</summary>')
        for proof in row['evidence']:
            filename=PurePosixPath(proof['screenshot']).name
            if not filename.startswith('step-') or not filename.endswith('.png'):continue
            if proof.get('available') is False:
                parts.append(f'<p>Missing screenshot: {e(proof["id"])} / {e(filename)}. This file is unavailable as supporting evidence.</p>')
                continue
            parts.append(f'<figure id="{e(proof["id"])}"><figcaption>{e(proof["id"])} · {e(proof["at"])} · {e(proof["action"])}<br><small>{e(proof["url"])}</small></figcaption><a href="{e(filename)}"><img loading="lazy" src="{e(filename)}" alt="Recorded browser screenshot {e(proof["id"])}"></a></figure>')
        parts.append('</details></article>')
    parts.append('</html>')
    return ''.join(parts)


def artifact_links(run_id,report_path):
    if not report_path:return {}
    return {key:f'/api/ai-qa/artifacts/{run_id}/{filename}' for key,filename in
            [('html','report.html'),('csv','audit.csv'),('summary','summary.txt'),('summary_json','summary.json')]
            if (report_path.parent/filename).is_file()}
