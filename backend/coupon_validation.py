"""Coupon execution and conservative verdicts for the AI QA agent only."""
import re
from playwright.sync_api import Error as BrowserError


def _reachable(item):
    return item.is_visible() and item.is_enabled() and item.evaluate('''el=>{const r=el.getBoundingClientRect();if(r.bottom<=0||r.top>=innerHeight||r.right<=0||r.left>=innerWidth)return false;const root=el.getRootNode();const hit=root.elementFromPoint(Math.max(0,Math.min(innerWidth-1,r.left+r.width/2)),Math.max(0,Math.min(innerHeight-1,r.top+r.height/2)));return !!hit&&(hit===el||el.contains(hit))}''')


def shadow_cart_text(page):
    """Read a rendered cart inside a hosted component, excluding page marketing."""
    return page.locator('input[placeholder*="coupon" i],input.item-quantity').evaluate_all(r'''els=>{
      const roots=new Set(),texts=[];
      for(const el of els){
        let root=el.getRootNode();while(root.host?.getRootNode()?.host)root=root.host.getRootNode();
        const host=root.host;if(!host||roots.has(root))continue;
        const r=el.getBoundingClientRect();if(!r.width||!r.height||r.bottom<=0||r.top>=innerHeight)continue;
        const walk=node=>{
          if(node.nodeType===Node.TEXT_NODE)return node.textContent;
          if(node.nodeType!==Node.ELEMENT_NODE&&node.nodeType!==Node.DOCUMENT_FRAGMENT_NODE)return '';
          if(node.nodeType===Node.ELEMENT_NODE){
            if(['STYLE','SCRIPT','NOSCRIPT'].includes(node.tagName))return '';
            const s=getComputedStyle(node);if(s.display==='none'||s.visibility==='hidden'||s.opacity==='0')return '';
            if(node.shadowRoot)return walk(node.shadowRoot)+'\n';
          }
          return [...node.childNodes].map(walk).join(' ')+'\n';
        };
        const text=walk(root).replace(/[ \t]+/g,' ').replace(/\n\s*\n/g,'\n').trim();
        if(/(?:your |shopping )?cart/i.test(text)&&/total|subtotal/i.test(text)){roots.add(root);texts.push(text.slice(0,10000))}
      }
      return texts.join('\n');
    }''')


def is_coupon_validation(scenario):
    return bool(re.search(r'grabon|coupon', scenario, re.I) and re.search(r'validat|verif|check|appl|test', scenario, re.I))


def search_firstcry_candidate(page):
    """Use the live homepage search; candidate eligibility is checked separately."""
    from urllib.parse import urlparse
    parsed=urlparse(page.url)
    if parsed.hostname not in {'firstcry.com','www.firstcry.com'} or parsed.path not in {'','/'}:
        return False
    fields=page.locator('input#search_box[type=search]')
    if not fields.count():
        fields=page.get_by_placeholder(re.compile(r'Search for a Category, Brand or Product',re.I))
    reachable=[fields.nth(i) for i in range(fields.count()) if _reachable(fields.nth(i))]
    if len(reachable)!=1:
        return False
    reachable[0].fill('cotton shirt',timeout=5000)
    reachable[0].press('Enter',timeout=5000)
    page.wait_for_timeout(1200)
    return True


def add_beardo_product(page, quantity):
    from urllib.parse import urlparse
    if urlparse(page.url).hostname not in {'beardo.in','www.beardo.in'} or '/products/' not in urlparse(page.url).path:
        return False
    if not 1 <= quantity <= 8:
        return False
    forms=page.locator('form[data-product-form]:visible')
    if forms.count()!=1:
        return False
    form=forms.first
    field=form.locator('input[name=quantity][type=number]')
    if field.count()!=1:
        return False
    for _ in range(8):
        current=int(field.input_value())
        if current==quantity:
            break
        control=form.locator('[data-quantity-plus]' if current<quantity else '[data-quantity-minus]')
        if control.count()!=1 or not control.is_enabled():
            return False
        control.click(timeout=5000)
    if int(field.input_value())!=quantity:
        return False
    action=form.locator('.cartx-atc-primary .cartx-add-to-cart:visible')
    if action.count()!=1:
        action=form.locator('button[type=submit]:visible')
    if action.count()!=1:
        return False
    action.click(timeout=5000)
    page.wait_for_timeout(1200)
    return True


def applied_coupon_savings(page, code):
    """Read only the visible card naming this applied code, preserving superscript cents."""
    return page.locator('div,span,p,section').evaluate_all(r'''(els,code)=>{
      const matches=[];
      for(const el of els){
        const r=el.getBoundingClientRect(),style=getComputedStyle(el);
        if(!r.width||!r.height||r.bottom<=0||r.top>=innerHeight||style.display==='none'||style.visibility==='hidden')continue;
        const text=(el.innerText||'').replace(/\s+/g,' ').trim();
        if(text.length>600||!text.includes(code)||!/applied/i.test(text)||!/saved/i.test(text))continue;
        const hit=el.getRootNode().elementFromPoint(Math.max(0,Math.min(innerWidth-1,r.left+r.width/2)),Math.max(0,Math.min(innerHeight-1,r.top+r.height/2)));
        if(!hit||!el.contains(hit))continue;
        const clone=el.cloneNode(true);
        clone.querySelectorAll('sup').forEach(s=>{const t=s.textContent.trim();if(/^\d{2}$/.test(t))s.replaceWith('.'+t)});
        const normalized=clone.textContent.replace(/\s+/g,' ').trim();
        const offset=normalized.indexOf(code);
        const after=normalized.slice(offset+code.length);
        const match=after.match(/applied\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)\s*saved/i)||after.match(/applied\s*saved\s*(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)/i)||normalized.match(/(?:you saved|saved)\s*(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)/i);
        if(match)matches.push({length:text.length,value:Number(match[1].replace(/,/g,''))});
      }
      matches.sort((a,b)=>a.length-b.length);
      return matches.length?matches[0].value:null;
    }''', code)


def restore_firstcry_quantity(page, product_url, quantity):
    """Restore only an identified test item's previously recorded quantity."""
    from urllib.parse import urlparse
    if urlparse(page.url).hostname != 'checkout.firstcry.com':
        return False
    match = re.search(r'/(\d+)/product-detail', product_url)
    if not match or not str(quantity).isdigit():
        return False
    product_id = match.group(1)
    marker = page.locator('.productDDQty' + product_id)
    if marker.count() != 1:
        return False
    marker.locator('xpath=ancestor::div[contains(@class,"prod_qty")]').click(timeout=5000)
    options = page.locator('[onclick^="changeProductQuantity"]:visible')
    selected = []
    for index in range(options.count()):
        option = options.nth(index)
        action = option.get_attribute('onclick') or ''
        if re.search(r'^changeProductQuantity\(\s*' + re.escape(str(quantity)) + r'\s*,', action) and re.search(r"['\"]" + product_id + r"['\"]", action):
            selected.append(option)
    if len(selected) != 1:
        return False
    selected[0].click(timeout=5000)
    for _ in range(10):
        page.wait_for_timeout(300)
        if marker.inner_text().strip() == str(quantity):
            return True
    return False


def firstcry_cart_snapshot(page):
    """Read identified cart rows, excluding recommendations and quantity menus."""
    from urllib.parse import urlparse
    if urlparse(page.url).hostname != 'checkout.firstcry.com':
        return []
    return page.locator('[class*="productDDQty"]').evaluate_all(r'''els=>{
      const rows=new Map();
      for(const el of els){
        const r=el.getBoundingClientRect(),s=getComputedStyle(el);
        if(!r.width||!r.height||s.visibility==='hidden'||s.display==='none')continue;
        const id=[...el.classList].map(c=>c.match(/^productDDQty(\d+)$/)).find(Boolean)?.[1];
        const quantity=(el.innerText||'').trim();
        if(!id||!/^\d{1,2}$/.test(quantity)||Number(quantity)<1)return [];
        if(rows.has(id))return [];
        rows.set(id,{product_id:id,quantity:Number(quantity)});
      }
      return [...rows.values()].sort((a,b)=>a.product_id.localeCompare(b.product_id));
    }''')


def verdict(evidence):
    result = evidence.get('coupon_result')
    eligibility = evidence.get('expected_code_discount', {}).get('eligibility_verified', False)
    if result=='rejected' and evidence.get('retailer_rejection_kind')=='inactive' and evidence.get('coupon_submitted'):
        return {'status':'inactive_at_checkout','explanation':'After submission, the retailer explicitly reported that this code was expired or no longer active. The tested cart received no coupon discount.','scope':'Observed retailer response for this test; not an inference from an agent or navigation failure.'}
    if result == 'automatic discount observed':
        return {'status':'inconclusive','explanation':'Retailer automatic savings were observed. Their attribution and the advertised offer terms still require verification; combined markdowns do not prove the source claim.'}
    if result == 'expired':
        return {
            'status': 'expired_by_retailer',
            'explanation': 'The retailer reported that the source-linked offer was expired or no longer valid before cart-level code validation.',
            'cart_validation_performed': False,
        }
    if result == 'rejected':
        return {'status': 'rejected', 'explanation': 'Retailer rejected the submitted code. This does not establish that the offer is false for every eligible customer.', 'eligibility_verified': eligibility}
    if result == 'accepted' and (evidence.get('source_eligibility_conflict') or evidence.get('source_eligibility_unresolved')):
        return {'status': 'inconclusive', 'explanation': 'Code accepted, but source eligibility labels require review before the advertised promise can be verified.'}
    if result == 'accepted' and evidence.get('promise_met') is True and eligibility:
        return {'status': 'works_as_advertised', 'explanation': 'Accepted coupon and observed savings match the calculated eligible discount.'}
    if result == 'accepted' and evidence.get('promise_met') is False and eligibility:
        return {'status': 'discount_mismatch', 'explanation': 'Accepted coupon savings differ from the calculated eligible discount.'}
    if result == 'accepted':
        return {'status': 'inconclusive', 'explanation': 'Code accepted; advertised savings or eligibility could not be fully established.'}
    return {'status': 'inconclusive', 'explanation': evidence.get('coupon_action_blocker') or 'No verified retailer response to this code was captured.'}


def visible_coupon_messages(page):
    messages = _surface_coupon_messages(page)
    for frame in getattr(page, 'frames', [])[1:]:
        try:
            if _reachable(frame.frame_element()):
                messages.extend(_surface_coupon_messages(frame))
        except BrowserError:
            continue
    return list(dict.fromkeys(messages))


def classify_coupon_response(messages,code,baseline=()):
    """Classify a new, visible response; conflicting evidence stays ambiguous."""
    positive=[]
    negative=[]
    exact=r'\b'+re.escape(code)+r'\s*["”]?\s+applied\b'
    rejection=r'invalid|expired|not applicable|not valid|cannot be applied|could not apply|unable to apply|no longer active|not active|not eligible'
    for message in messages:
        if message in baseline:continue
        if re.search(exact,message,re.I):positive.append(message)
        if re.search(r'coupon|discount|promo|voucher|\bcode\b',message,re.I) and re.search(rejection,message,re.I):negative.append(message)
    if positive and negative:return {'status':'ambiguous','message':'Conflicting coupon acceptance and rejection messages were visible.'}
    candidates=positive or negative
    if not candidates:return None
    return {'status':'accepted' if positive else 'rejected','message':min(candidates,key=len)}


def _surface_coupon_messages(page):
    return page.locator('p,span,div,label,[role=alert]').evaluate_all(r'''els=>[...new Set(els.map(el=>{
      const text=(el.innerText||'').replace(/\s+/g,' ').trim(),r=el.getBoundingClientRect();
      if(text.length<4||text.length>250||!r.width||!r.height||!/coupon|discount|promo|voucher|\bapplied\b|invalid.{0,20}code/i.test(text))return null;
      if(r.bottom<=0||r.top>=innerHeight||r.right<=0||r.left>=innerWidth)return null;
      const hit=el.getRootNode().elementFromPoint(Math.max(0,Math.min(innerWidth-1,r.left+r.width/2)),Math.max(0,Math.min(innerHeight-1,r.top+r.height/2)));
      if(!hit||!el.contains(hit))return null;
      for(let p=el;p;p=p.parentElement){const s=getComputedStyle(p);if(s.display==='none'||s.visibility==='hidden'||s.opacity==='0'||p.getAttribute('aria-hidden')==='true')return null}
      return text;
    }).filter(Boolean))].slice(0,40)''')


def retailer_offer_rejection(page):
    """Return a visible terminal rejection from a retailer redemption page.

    This is intentionally separate from cart coupon submission: a retailer may
    reject the source-linked offer before a product or cart is reached. That is
    useful mismatch evidence, but it must never be reported as a cart test.
    """
    messages = visible_coupon_messages(page)
    body = page.locator('body').inner_text(timeout=5_000) if page.locator('body').count() else ''
    candidates = messages + [line.strip() for line in body.splitlines() if 4 <= len(line.strip()) <= 250]
    terminal = re.compile(
        r'coupon(?:\s+code)?\s+(?:has\s+)?expired|offer\s+is\s+no\s+longer\s+valid|'
        r'(?:coupon|offer|promo(?:\s+code)?)\s+(?:is\s+)?(?:invalid|expired|not\s+valid)',
        re.I,
    )
    for message in candidates:
        if terminal.search(message):
            return re.sub(r'\s+', ' ', message).strip()[:300]
    return ''


def dismiss_checkout_address_sheet(page):
    """Dismiss GoKwik's optional delivery sheet without supplying an address."""
    from urllib.parse import urlparse
    for frame in getattr(page, 'frames', [])[1:]:
        try:
            if urlparse(frame.url).hostname != 'pdp.gokwik.co' or not _reachable(frame.frame_element()):
                continue
            pin = frame.locator('#pincode-input')
            if not pin.count() or not pin.first.is_visible():
                continue
            if not re.search(r'add delivery address', frame.locator('body').inner_text(timeout=1000), re.I):
                continue
            buttons = frame.locator('button.close-button')
            reachable = [buttons.nth(i) for i in range(buttons.count()) if _reachable(buttons.nth(i))]
            if len(reachable) == 1:
                reachable[0].click(timeout=5000)
                page.wait_for_timeout(500)
                return True
        except BrowserError:
            continue
    return False


def submit_coupon(page, code, _opened=False):
    """Use only an explicit, unique coupon field and an unambiguous Apply action."""
    dismiss_checkout_address_sheet(page)
    surface = page
    checkout_frames = []
    for frame in getattr(page, 'frames', [])[1:]:
        try:
            if _reachable(frame.frame_element()):
                text = frame.locator('body').inner_text(timeout=1000)
                from urllib.parse import urlparse
                summary=bool(re.search(r'order summary',text,re.I) or (urlparse(frame.url).hostname=='pdp.gokwik.co' and re.search(r'\b\d+\s+items?\b',text,re.I) and re.search(r'₹|Rs\.?',text)))
                if summary and (re.search(r'coupon',text,re.I) or frame.locator('input[placeholder*="coupon" i],input[placeholder*="promo" i],input#discount').count()):
                    checkout_frames.append(frame)
        except BrowserError:
            continue
    if len(checkout_frames) == 1:
        surface = checkout_frames[0]
    inputs = surface.locator('input:visible')
    candidates = []
    for index in range(min(inputs.count(), 100)):
        item = inputs.nth(index)
        if not item.is_visible() or not item.is_enabled():
            continue
        if not _reachable(item):
            continue
        details = item.evaluate("el=>({type:el.type,description:`${el.placeholder||''} ${el.getAttribute('aria-label')||''} ${el.name||''} ${el.id||''} ${[...(el.labels||[])].map(label=>label.innerText).join(' ')}`})")
        if details['type'] in {'text', 'search', ''} and re.search(r'coupon|promo|voucher', details['description'], re.I):
            candidates.append(item)
    if not candidates and not _opened:
        launchers=surface.get_by_text(re.compile(r'^\s*(?:apply coupon|enter coupon code|view all coupons)\s*$',re.I))
        visible=[launchers.nth(i) for i in range(launchers.count()) if _reachable(launchers.nth(i))]
        if len(visible)==1:
            visible[0].click(timeout=5000)
            page.wait_for_timeout(500)
            return submit_coupon(page, code, _opened=True)
    if len(candidates) != 1:
        if not candidates and surface is page and not getattr(page, '_ai_qa_checkout_opened', False):
            from urllib.parse import urlparse
            if urlparse(page.url).hostname in {'beardo.in','www.beardo.in'}:
                links=page.get_by_text(re.compile(r'^\s*checkout\s*$',re.I))
                reachable=[links.nth(i) for i in range(links.count()) if _reachable(links.nth(i))]
                if len(reachable)==1:
                    reachable[0].click(timeout=5000)
                    page._ai_qa_checkout_opened=True
                    page.wait_for_timeout(1500)
                    return 'checkout_opened'
        return 'Coupon field is missing or ambiguous; no code was submitted.'
    field = candidates[0]
    field.fill('', timeout=5000)
    field.press_sequentially(code,delay=40,timeout=5000)
    field.press('Tab',timeout=5000)
    if field.input_value().strip()!=code:
        return 'Coupon entry changed before Apply; the captured code was not submitted.'
    # Search outward from this field, so delivery PIN Apply is never selected.
    for depth in range(1, 5):
        container = field.locator('xpath=' + '/'.join(['..'] * depth))
        buttons = container.locator('button, [role=button], input[type=submit], a, [onclick]')
        eligible = []
        for index in range(min(buttons.count(), 30)):
            button = buttons.nth(index)
            if not _reachable(button):
                continue
            label = button.evaluate("el=>(el.innerText||el.value||el.getAttribute('aria-label')||'').trim()")
            coupon_arrow = depth == 1 and button.evaluate("el=>el.matches('button.prv-submit-button')&&!!el.closest('.prv-coupon-input-container')")
            if re.fullmatch(r'apply(?: coupon| code)?', label, re.I) or coupon_arrow:
                eligible.append(button)
        if len(eligible) == 1:
            eligible[0].click(timeout=5000)
            page.wait_for_timeout(300)
            # FirstCry renders a temporary login notice instead of validating
            # anonymous coupons. Follow its visible login action, never credentials.
            notices = page.locator('.aplycpn_snackbar.goTop')
            if notices.count() and notices.first.is_visible() and re.search(r'login|sign.in', notices.first.inner_text(), re.I):
                login = notices.first.get_by_text(re.compile(r'^\s*login(?: now)?\s*$',re.I))
                if login.count()==1 and login.first.is_visible():
                    login.first.click(timeout=5000)
                    try:
                        page.wait_for_load_state('domcontentloaded', timeout=10000)
                        page.locator('input[type=tel]:visible,input[type=email]:visible,input[type=password]:visible,input[placeholder*="mobile" i]:visible,input[placeholder*="email" i]:visible').first.wait_for(state='visible',timeout=8000)
                    except BrowserError:
                        pass
                return 'authentication_required'
            page.wait_for_timeout(1200)
            return 'submitted'
        if len(eligible) > 1:
            break
    return 'Coupon Apply control is missing or ambiguous; the code was filled but not submitted.'
