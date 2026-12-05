"""Bounded coupon transactions for stores with inspected browser contracts.

The planner is deliberately outside the transaction: source -> product -> stable
cart -> one coupon submission -> measured response -> checkout -> evidence.
An unsupported control stops that offer instead of inventing a next click.
"""
import re
from decimal import Decimal
from urllib.parse import urlparse,urljoin
from playwright.sync_api import sync_playwright,Error as BrowserError,TimeoutError as BrowserTimeout
from coupon_inventory import collect_inventory
from coupon_validation import _reachable,submit_coupon,visible_coupon_messages,applied_coupon_savings,shadow_cart_text,classify_coupon_response,add_beardo_product
from qa_workflow import build_plan,parse_terms,expected_discount


PROFILES={
    'https://www.grabon.in/themancompany-coupons/':{
        'host':'themancompany.com',
        'product':'https://www.themancompany.com/products/eau-de-toilette-i-black-100ml',
        'adapter':'hosted_sidecart_v1',
        'codes':{'TMCGRAB20','GET10'},
    },
    'https://www.grabon.in/mcaffeine-coupons/':{
        'host':'mcaffeine.com',
        'product':'https://www.mcaffeine.com/products/damage-repair-shampoo-bond-strengthening-250ml',
        'adapter':'native_cart_hosted_checkout_v1',
        'codes':{'NEW20','GET20','COFFEE','FIEN30'},
        'products':{
            'COFFEE':'https://www.mcaffeine.com/products/green-tea-15-vitamin-c-face-serum-for-glowing-skin-reduces-dark-spots-30-ml',
            'FIEN30':'https://www.mcaffeine.com/products/fierce-perfume-for-men-citrusy-scent-100ml',
        },
    },
    'https://www.grabon.in/beardo-coupons/':{
        'host':'beardo.in','adapter':'cartx_hosted_checkout_v1',
        'codes':{'BEARD10','BEARDO10','BD100'},
        'products':{'BEARD10':'https://beardo.in/products/beardo-de-tan-har-roz-kit-new',
                    'BEARDO10':'https://beardo.in/products/beardo-whisky-smoke-perfume-edp',
                    'BD100':'https://beardo.in/products/beardo-don-trimmer'},
        'quantities':{'BEARD10':2,'BEARDO10':1,'BD100':1},
    },
}


def record_evidence(run,message,page,action):
    import browser_agent as agent
    agent._record(run,message,page,action=action)
    if not run.events[-1].get('screenshot'):
        raise ValueError(f'Required {action} screenshot was not captured. Evidence is incomplete; this offer cannot be marked verified.')


def matching_stores(scenario):
    plan=build_plan(scenario,{})
    stores=[]
    for url in plan.get('store_urls',[]):
        parsed=urlparse(url)
        if parsed.username or parsed.password:return []
        stores.append('https://www.grabon.in'+parsed.path.rstrip('/')+'/')
    # Preserve page-order audits of every offer (including no-code offers) in
    # the existing runner; this path is for explicit eligible-coupon testing.
    if re.search(r'first\s+\d+.*(?:page order|distinct offers)',scenario,re.I):return []
    return stores if stores and all(store in PROFILES for store in stores) else []


def coupon_component(terms):
    parsed=parse_terms(terms)
    extra=next((match for match in re.finditer(r'(?:extra|additional)\s+(\d+(?:\.\d+)?)\s*%\s*off',terms,re.I)
                if not re.search(r'prepaid|bank|card payment',terms[match.end():match.end()+65],re.I)),None)
    if extra:parsed.update(kind='percent',value=float(extra.group(1)),up_to=False)
    minimum=re.search(r'order\s+worth\s*(?:₹|Rs\.?)\s*([\d,]+(?:\.\d{1,2})?)',terms,re.I)
    if minimum:parsed['minimum']=float(minimum.group(1).replace(',',''))
    parsed['eligibility_verified']=False
    return parsed


def source_card(page,code):
    """Bind the transaction to a coupon identity, never a stale card index."""
    cards=page.locator(f'.gc-box:not([data-gcpn-type="Suggested"]):has([data-code="{code}"])')
    cards.first.wait_for(state='attached',timeout=10000)
    eligible=[cards.nth(i) for i in range(cards.count()) if not cards.nth(i).evaluate("el=>!!el.closest('.suggested-coupons-boxes')")]
    if not eligible:raise ValueError('The selected source coupon is absent or only shown as another merchant advertisement.')
    card=eligible[0]
    panel=card.locator('.cpn-det-v2')
    if panel.is_visible():return card
    details=card.locator('button[aria-label^="Show Details"]:visible')
    details.first.wait_for(state='visible',timeout=5000)
    if details.first.get_attribute('data-content-state')!='open':details.first.click(timeout=5000)
    try:
        panel.wait_for(state='visible',timeout=3000)
    except BrowserTimeout:
        # DOMContentLoaded can precede the site's event-handler initialization.
        # Reobserve after load; never toggle a panel which has since opened.
        page.wait_for_load_state('load',timeout=10000)
        if not panel.is_visible() and details.first.get_attribute('data-content-state')!='open':
            details.first.click(timeout=5000)
        panel.wait_for(state='visible',timeout=5000)
    return card


def follow_source_coupon(page,card,code):
    controls=card.locator('[data-inner-type="cpn-code"]:visible').filter(has_text=re.compile(r'^\s*'+re.escape(code)+r'\s*$',re.I))
    if controls.count()!=1:raise ValueError('The selected source card has no unique visible retailer/coupon action.')
    controls.first.click(timeout=10000)
    page.wait_for_timeout(700)


def hosted_total(page,adapter='hosted_sidecart_v1'):
    label_pattern=(r'^\s*subtotal\s*$' if adapter=='native_cart_hosted_checkout_v1' else
                   r'^\s*total amount\s*$' if adapter=='cartx_hosted_checkout_v1' else r'^\s*estimated total\s*$')
    labels=page.get_by_text(re.compile(label_pattern,re.I))
    values=[]
    for i in range(labels.count()):
        label=labels.nth(i)
        if not label.is_visible():continue
        value=label.evaluate(r'''el=>{
          const read=node=>{
            if(node.nodeType===Node.TEXT_NODE)return node.textContent;
            if(node.nodeType!==Node.ELEMENT_NODE)return '';
            const s=getComputedStyle(node);if(s.display==='none'||s.visibility==='hidden'||s.textDecorationLine.includes('line-through'))return '';
            return [...node.childNodes].map(read).join(' ');
          };
          for(let p=el.parentElement,d=0;p&&d<5;p=p.parentElement,d++){
            const text=read(p).replace(/\s+/g,' ').trim();if(text.length>350)break;
            const matches=[...text.matchAll(/(?:₹|Rs\.?)\s*([\d,]+(?:\.\d{1,2})?)/gi)];
            if(matches.length===1)return Number(matches[0][1].replace(/,/g,''));
          }
          return null;
        }''')
        if value is not None:values.append(value)
    return values[0] if len(values)==1 else None


def stable_cart(page,timeout=12000,adapter='hosted_sidecart_v1'):
    previous=None
    for _ in range(timeout//400):
        selector=('input[id^="Drawer-quantity-"]:visible' if adapter=='native_cart_hosted_checkout_v1' else
                  'input.cartx-drawer-product-quantity-input:visible' if adapter=='cartx_hosted_checkout_v1' else 'input.item-quantity:visible')
        quantity=page.locator(selector)
        if quantity.count()==1:
            total=hosted_total(page,adapter)
            snapshot={'quantity':quantity.first.input_value(),'total':total}
            if total is not None and snapshot==previous:return snapshot
            previous=snapshot
        page.wait_for_timeout(400)
    raise ValueError('The supported cart did not expose one identified item and a stable estimated total. No coupon was submitted.')


def checkout_total(frame):
    text=frame.locator('body').evaluate('''body=>{
      const read=node=>{
        if(node.nodeType===Node.TEXT_NODE)return node.textContent;
        if(node.nodeType!==Node.ELEMENT_NODE||['STYLE','SCRIPT'].includes(node.tagName))return '';
        const s=getComputedStyle(node);if(s.display==='none'||s.visibility==='hidden'||s.textDecorationLine.includes('line-through'))return '';
        return [...node.childNodes].map(read).join(' ')+'\\n';
      };return read(body);
    }''')
    match=re.search(r'\b\d+\s+items?\s*(?:\n\s*)+(?:₹|Rs\.?)\s*([\d,]+(?:\.\d{1,2})?)',text,re.I)
    return float(match.group(1).replace(',','')) if match else None


def open_checkout(page,adapter):
    if adapter in {'native_cart_hosted_checkout_v1','cartx_hosted_checkout_v1'}:
        # On this inspected native cart, "Place Order" is a type=button
        # bound to the GoKwik SDK checkout opener, not order confirmation.
        handler=page.evaluate("typeof window.onCheckoutClick==='function'?window.onCheckoutClick.toString():''")
        if 'window.gokwikSdk' not in handler:raise ValueError('The inspected checkout SDK handler changed; no ambiguous Place Order control was clicked.')
        buttons=page.locator('button[type=button][onclick="onCheckoutClick(this)"]:visible')
        if buttons.count()!=1:raise ValueError('The inspected SDK checkout opener is not unique.')
        buttons.first.click(timeout=10000)
    else:
        checkout=page.get_by_role('button',name=re.compile(r'^\s*checkout\s*$',re.I))
        buttons=[checkout.nth(i) for i in range(checkout.count()) if _reachable(checkout.nth(i))]
        if len(buttons)!=1:raise ValueError('No unique supported Checkout control was visible.')
        buttons[0].click(timeout=10000)
    return wait_checkout_frame(page)


def wait_checkout_frame(page):
    for _ in range(25):
        for frame in page.frames[1:]:
            if urlparse(frame.url).hostname=='pdp.gokwik.co' and frame.frame_element().is_visible():
                text=frame.locator('body').inner_text(timeout=1500)
                if re.search(r'login to continue|shipping address|delivery address',text,re.I):return frame
        page.wait_for_timeout(400)
    raise ValueError('Checkout did not expose the supported hosted order/sign-in form.')


def run_supported(run,stores):
    import browser_agent as agent
    run.test_plan=build_plan(run.scenario,agent._scenario_requirements(run.scenario))
    run.test_plan['store_urls']=list(stores)
    run.test_plan['execution_engine']='supported_store_transactions'
    run.verification_required={key:True for key in ['coupon_extracted','retailer_opened','product_selected','cart_reached','coupon_result_observed','discount_result_observed','checkout_reached']}
    run.test_plan['requirements']=dict(run.verification_required)
    run.status='running'
    agent._persist(run)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for source in stores:
                profile=PROFILES[source]
                source_page=browser.new_page(viewport={'width':1440,'height':1000})
                source_page.goto(source,wait_until='domcontentloaded',timeout=30000)
                source_page.wait_for_timeout(1200)
                inventory=collect_inventory(source_page)
                run.source_inventories[source]=inventory
                codes=[row for row in inventory if row['code'] and re.fullmatch(r'[A-Za-z0-9_-]{3,30}',row['code']) and not row['duplicate'] and not row.get('excluded')]
                requested=[row for row in codes if re.search(r'(?<![A-Za-z0-9])'+re.escape(row['code'])+r'(?![A-Za-z0-9])',run.scenario,re.I)]
                candidates=(requested or [row for row in codes if row['code'].upper() in profile['codes']])
                selected=[]
                for row in candidates:
                    card=source_card(source_page,row['code'])
                    row=dict(row,expanded_terms=card.inner_text())
                    if re.search(r'new user|first (?:order|purchase)|app.only|bank|card payment',row['expanded_terms'],re.I):continue
                    selected.append(row)
                    if len(selected)==run.test_plan['offer_count']:break
                source_page.context.close()
                for row in selected:
                    if run.stop_requested:break
                    agent._reset_offer(run)
                    run.status='running'
                    run.result=''
                    run.error=''
                    page=browser.new_page(viewport={'width':1440,'height':1000})
                    # Preserve requested identity even if navigation/expansion fails.
                    # Previously captured terms are identified as inventory evidence;
                    # they do not establish a fresh transaction or merchant verdict.
                    run.offer_evidence.update(source_url=source,merchant_name=row.get('merchant') or profile['host'],
                        coupon_code=row['code'],offer_type='code',advertised_claim=row['claim'],
                        source_position=row['position'],distinct_position=row['distinct_position'],
                        inventory_terms=row.get('expanded_terms',''),source_capture_status='not_yet_captured',
                        store_adapter=profile['adapter'])
                    try:
                        page.goto(source,wait_until='domcontentloaded',timeout=30000)
                        card=source_card(page,row['code'])
                        current_position=card.evaluate("el=>[...document.querySelectorAll('.gc-box')].indexOf(el)+1")
                        current_claim=card.locator('.title').inner_text()
                        run.offer_evidence.update(source_url=source,merchant_name=row.get('merchant') or profile['host'],coupon_code=row['code'],offer_type='code',advertised_claim=current_claim,advertised_terms=card.inner_text(),source_position=current_position,distinct_position=row['distinct_position'],source_captured_at=agent._now(),source_capture_status='captured',store_adapter=profile['adapter'])
                        run.verification['coupon_extracted']=True
                        record_evidence(run,'Captured this exact source coupon and its expanded terms.',page,'source_offer_captured')
                        if row['code'].upper() not in profile['codes']:raise ValueError('No product/category contract has been qualified for this requested coupon. This is not a coupon rejection.')
                        follow_source_coupon(page,card,row['code'])
                        detail_followed=False
                        for _ in range(30):
                            merchant=[tab for tab in page.context.pages if (urlparse(tab.url).hostname or '').removeprefix('www.')==profile['host']]
                            if merchant:page=merchant[-1];break
                            detail=[tab for tab in page.context.pages if (urlparse(tab.url).hostname or '').removeprefix('www.')=='grabon.in' and '/coupon-codes/' in tab.url]
                            if detail and not detail_followed:
                                links=detail[-1].get_by_text(re.compile(r'^\s*Go To .+ Website\s*$',re.I))
                                visible=[links.nth(i) for i in range(links.count()) if links.nth(i).is_visible()]
                                if len(visible)==1:
                                    visible[0].click(timeout=5000)
                                    detail_followed=True
                            page.wait_for_timeout(400)
                        else:raise ValueError('The source retailer link did not reach the expected merchant. No guessed retailer link was used.')
                        run.verification['retailer_opened']=True
                        agent._record(run,'Followed the source link to the expected retailer.',page,action='retailer_opened')
                        product=profile.get('products',{}).get(row['code'].upper()) or profile.get('product')
                        explicit_products=[url.rstrip('.,;:)') for url in re.findall(r'https?://[^\s<>"\']+',run.scenario) if (urlparse(url).hostname or '').removeprefix('www.')==profile['host'] and '/products/' in url]
                        if explicit_products and product not in explicit_products:raise ValueError('The scenario names another product; no unrequested product was substituted. That product requires qualification.')
                        page.goto(product,wait_until='domcontentloaded',timeout=30000)
                        if re.search(r'connection needs to be verified|verify you are human|security verification|captcha',page.locator('body').inner_text(timeout=3000),re.I):
                            run.offer_evidence['retailer_blocker_kind']='security_verification_required'
                            raise ValueError('Retailer requires connection/security verification. No product or coupon action was attempted on this page; qualification is blocked by retailer access.')
                        if '/products/' not in urlparse(page.url).path:raise ValueError('The qualified product redirected away; availability must be requalified.')
                        cartx=profile['adapter']=='cartx_hosted_checkout_v1'
                        form=page.locator('.cartx-product-button-wrap.cartx-atc-primary .cartx-add-to-cart:visible' if cartx else 'form[action*="/cart/add"] button.product-form__submit:visible')
                        form.first.wait_for(state='visible',timeout=10000)
                        if form.count()!=1 or not form.first.is_enabled():raise ValueError('Qualified product has no unique available primary Add to Cart control.')
                        run.offer_evidence['product']={'url':agent._safe_url(page.url),'name':page.title(),'eligibility':'unverified before retailer response'}
                        run.verification['product_selected']=True
                        agent._record(run,'Observed the qualified product and its available purchase control.',page,action='product_selected')
                        if cartx:
                            if not add_beardo_product(page,profile['quantities'][row['code'].upper()]):raise ValueError('The qualified product quantity/Add to Cart contract changed.')
                        else:form.first.click(timeout=10000)
                        page.wait_for_timeout(1500)
                        cart=page.locator('a[href="/cart"]')
                        if cart.count() and not cartx:page.goto(urljoin(page.url,'/cart'),wait_until='domcontentloaded',timeout=30000)
                        before=stable_cart(page,adapter=profile['adapter'])
                        run.offer_evidence.update(before_coupon={'total':before['total']},cart_amounts={'total':before['total']},cart_page_url=agent._safe_url(page.url),cart_baseline=before,cart_isolation='fresh_browser_context_per_coupon')
                        run.verification['cart_reached']=True
                        terms=coupon_component(run.offer_evidence['advertised_terms'])
                        if before['total']<terms.get('minimum',0):raise ValueError('The selected cart is below the captured minimum purchase requirement. No coupon was submitted.')
                        record_evidence(run,'Observed the test product line in a fresh cart and recorded its quantity and stable pre-coupon total.',page,'cart_baseline_recorded')
                        frame=None
                        if profile['adapter'] in {'native_cart_hosted_checkout_v1','cartx_hosted_checkout_v1'}:
                            frame=open_checkout(page,profile['adapter'])
                            if checkout_total(frame)!=before['total']:raise ValueError('Hosted checkout baseline differs from the native cart; attribution is unverified.')
                        baseline=visible_coupon_messages(page)
                        submission=submit_coupon(page,row['code'])
                        if submission!='submitted':raise ValueError(submission)
                        run.offer_evidence['coupon_submitted']=True
                        agent._record(run,'Entered the exact captured coupon and clicked its Apply control once.',page,action='coupon_submitted')
                        result=None
                        for _ in range(15):
                            messages=visible_coupon_messages(page)
                            observed=classify_coupon_response(messages,row['code'],baseline)
                            if observed and observed['status']!='ambiguous':result=(observed['status'],observed['message']);break
                            page.wait_for_timeout(400)
                        if not result:raise ValueError('No visible response to the exact submitted coupon was captured. Application remains unverified.')
                        run.offer_evidence.update(coupon_result=result[0],retailer_result=agent._scrub_text(result[1]))
                        if result[0]=='rejected' and re.search(r'no longer active|expired',result[1],re.I):
                            run.offer_evidence['retailer_rejection_kind']='inactive'
                        run.verification['coupon_result_observed']=True
                        record_evidence(run,'Visible retailer response: '+result[1],page,'coupon_response_detected')
                        after=stable_cart(page,adapter=profile['adapter'])
                        if frame is not None:
                            total=checkout_total(frame)
                            if total is None:raise ValueError('Hosted checkout total was not readable after coupon response.')
                            after['total']=total
                        if after['quantity']!=before['quantity']:raise ValueError('Cart quantity changed during coupon validation. Discount comparison is unverified.')
                        run.offer_evidence['cart_after_coupon']=dict(after)
                        amount=applied_coupon_savings(frame or page,row['code']) if result[0]=='accepted' else 0
                        run.offer_evidence.update(coupon_result=result[0],retailer_result=agent._scrub_text(result[1]),cart_amounts={'total':after['total']})
                        run.verification['coupon_result_observed']=True
                        if amount is not None:
                            run.offer_evidence['actual_discount']={'kind':'fixed','currency':'INR','value':amount,'basis':'Exact code savings card' if result[0]=='accepted' else 'Explicit rejection of submitted code'}
                            run.verification['discount_result_observed']=True
                        terms=coupon_component(run.offer_evidence['advertised_terms'])
                        terms['eligibility_verified']=bool(result[0]=='accepted' and amount is not None)
                        run.offer_evidence['expected_code_discount']=terms
                        run.offer_evidence['eligible_subtotal']=before['total']
                        calculated=expected_discount(terms,before['total'])
                        if calculated is None and terms.get('up_to') and terms.get('kind')=='percent' and result[0]=='accepted':
                            upper=Decimal(str(before['total']))*Decimal(str(terms['value']))/100
                            if amount is not None and abs(Decimal(str(amount))-upper)<=Decimal('.01'):
                                calculated=upper
                                run.offer_evidence['up_to_maximum_observed_for_tested_cart']=True
                        if calculated is not None and amount is not None:
                            run.offer_evidence['calculated_expected_discount']=float(calculated)
                            run.offer_evidence['promise_met']=abs(Decimal(str(amount))-calculated)<=Decimal('.01')
                        run.offer_evidence['comparison_scope']='Coupon component on this isolated cart. Catalogue-wide up-to discounts and prepaid-only benefits are not verified.'
                        run.offer_evidence['observed_total_change']={'currency':'INR','before':before['total'],'after':after['total'],'reduction':round(before['total']-after['total'],2)}
                        agent._record(run,f'Retailer {result[0]} code {row["code"]}. Exact-code discount: {amount if amount is not None else "unverified"} INR.',page,action='coupon_result_observed')
                        if frame is None:frame=open_checkout(page,profile['adapter'])
                        agent._record(run,'Opened the real hosted checkout; verifying the address stage rather than treating the cart button as checkout proof.',page,action='checkout_opened')
                        for _ in range(3):
                            fields=agent._credentials_needed(page)
                            if fields:
                                if not agent._pause_for_inputs(run,page,fields,f'{row["code"]}: retailer sign-in is required to inspect checkout. Supply only the requested tester input.'):
                                    break
                            text=frame.locator('body').inner_text(timeout=2000)
                            address=frame.locator('input#pincode-input:visible,input[autocomplete="address-line1"]:visible,input[autocomplete="postal-code"]:visible')
                            if address.count() and re.search(r'add delivery address|shipping address|delivery address',text,re.I):
                                run.verification['checkout_reached']=True
                                count=re.search(r'\b(\d+)\s+items?\b',text,re.I)
                                run.offer_evidence['checkout']={'url':agent._safe_url(page.url),'frame_url':agent._safe_url(frame.url),'stage':'delivery_address_required','payment_ready':False,'captured_at':agent._now(),'coupon_present':bool(re.search(re.escape(row['code']),text,re.I)),'item_count':int(count.group(1)) if count else None,'total':checkout_total(frame)}
                                record_evidence(run,'Observed the actual checkout delivery-address form and order summary. No address, order or payment was submitted.',page,'checkout_verified')
                                break
                            if not fields:break
                        if run.stop_requested:break
                        if not run.verification.get('checkout_reached'):raise ValueError('Checkout address form was not verified. Login alone is not checkout completion.')
                        if result[0]=='accepted' and not run.offer_evidence['checkout']['coupon_present']:raise ValueError('The accepted cart coupon was not visible in checkout. Its persistence remains unverified.')
                        checkout_quote=run.offer_evidence['checkout']
                        if checkout_quote['total'] is None or abs(checkout_quote['total']-after['total'])>.01:raise ValueError('The checkout total differs from the measured coupon total; the final price remains unverified.')
                        if checkout_quote['item_count']!=int(after['quantity']):raise ValueError('The checkout item count differs from the isolated cart quantity.')
                        if not run.verification.get('discount_result_observed'):raise ValueError('Checkout reached, but coupon-specific savings were not measured.')
                        record_evidence(run,'Captured the coupon response, measured discount outcome and actual checkout address stage for this offer.',page,'offer_verified')
                        agent._finalize_offer(run,'verified')
                    except (BrowserError,ValueError) as exc:
                        run.result=agent._scrub_text(str(exc).splitlines()[0])
                        agent._record(run,run.result,page,action='offer_blocked')
                        agent._finalize_offer(run,'blocked',run.result)
                    finally:
                        page.context.close()
                if run.stop_requested:break
            browser.close()
        expected=run.test_plan['requested_total']
        run.status='cancelled' if run.stop_requested else 'completed' if len(run.offer_results)==expected and all(row['status']=='verified' for row in run.offer_results) else 'blocked'
        run.result=f'Recorded {len(run.offer_results)} of {expected} requested eligible coupon transactions. Review coupon validity separately from workflow completion.'
    except Exception as exc:
        run.status='failed'
        run.error=agent._scrub_text(f'Supported store transaction interrupted: {type(exc).__name__}: {str(exc).splitlines()[0]}')
    finally:
        agent._persist(run)
        from coupon_bundle import write_bundle
        write_bundle(run.report_path)
        run.api_key=''
        run.api_keys.clear()
