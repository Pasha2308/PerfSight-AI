"""Deterministic QA stages and evidence ledger; independent of model output."""
from copy import deepcopy
import re
from decimal import Decimal, ROUND_HALF_UP


def expected_discount(terms, eligible_subtotal):
    """Compute only guaranteed, eligible promotions; unknown eligibility stays unknown."""
    if eligible_subtotal is None or terms.get('up_to') or not terms.get('eligibility_verified'):
        return None
    subtotal = Decimal(str(eligible_subtotal))
    if subtotal < Decimal(str(terms.get('minimum', 0))):
        return Decimal('0.00')
    if terms.get('kind') == 'percent':
        value = subtotal * Decimal(str(terms['value'])) / 100
    elif terms.get('kind') == 'fixed':
        value = Decimal(str(terms['value']))
    else:
        return None
    if terms.get('maximum') is not None:
        value = min(value, Decimal(str(terms['maximum'])))
    return min(value, subtotal).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def parse_terms(text):
    """Extract explicit numeric terms without assuming product eligibility."""
    money = r'(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)'
    percent = re.search(r'(\d+(?:\.\d+)?)\s*%\s*(?:off|discount)', text, re.I)
    fixed = re.search(money + r'\s*(?:off|discount|extra)', text, re.I)
    result = {'up_to': False, 'eligibility_verified': False}
    buy_get = re.search(r'buy\s*(?:any\s*)?(\d+)\s*(?:&|and)?\s*get\s*(\d+)\s*(?:products?\s*)?free', text, re.I)
    if buy_get:
        buy, free = int(buy_get.group(1)), int(buy_get.group(2))
        return dict(result, kind='buy_get', buy=buy, free=free,
                    required_items=buy+free, unrestricted=False)
    if fixed:
        result.update(kind='fixed', value=float(fixed.group(1).replace(',', '')))
    elif percent:
        result.update(kind='percent', value=float(percent.group(1)))
    advertised = fixed or percent
    if advertised:
        result['up_to'] = bool(re.search(r'up\s+to\s*$',text[max(0,advertised.start()-20):advertised.start()],re.I))
    for key, pattern in [('minimum', r'(?:minimum|min(?:imum)? spend)[^\n\d]{0,60}' + money),
                         ('maximum', r'(?:maximum(?: discount)?|max(?:imum)? discount|capped at)[^\n\d]{0,60}' + money)]:
        match = re.search(pattern, text, re.I)
        if match:
            result[key] = float(match.group(1).replace(',', ''))
    result['unrestricted'] = bool(re.search(r'all products|every product', text, re.I)) and not bool(re.search(r'exclu|select brands|select products|seller|membership|mrp|bank|app.only|new user', text, re.I))
    return result


def cart_amounts(text):
    result = {}
    for key, label in [('subtotal', r'(?:eligible )?subtotal'), ('total', r'(?:grand total|order total|total payable|total amount)'), ('discount', r'(?:coupon discount|promotion discount)')]:
        match = re.search(r'(?:^|\n)\s*' + label + r'\s*[:\-−]?\s*(?:(?:₹|rs\.?|inr)\s*)?([\d,]+(?:\.\d{1,2})?)', text, re.I)
        if match:
            result[key] = float(match.group(1).replace(',', ''))
    return result

STAGES = [('discover', 'coupon_extracted'), ('retailer', 'retailer_opened'),
          ('product', 'product_selected'), ('cart', 'cart_reached'),
          ('promotion', 'coupon_result_observed'), ('discount', 'discount_result_observed'),
          ('checkout', 'checkout_reached')]


def build_plan(scenario, requirements):
    count = re.search(r'\b(\d+)\s+(?:(?:distinct|eligible)\s+)*(?:offers?|coupons?)\b', scenario, re.I)
    offer_count = max(1, min(int(count.group(1)), 5)) if count else (2 if re.search(r'(?:few|multiple|several)\s+(?:distinct\s+)?offers', scenario, re.I) else 1)
    urls = re.findall(r'https?://[^\s<>"\']+', scenario)
    from urllib.parse import urlparse
    stores = list(dict.fromkeys(url.rstrip('.,;:)') for url in urls
        if re.search(r'(?:^|\.)grabon\.in$', urlparse(url).hostname or '', re.I)
        and re.fullmatch(r'/[^/]+-coupons/?', urlparse(url).path)))
    return {'offer_count': offer_count, 'count_assumption': count is None,
            'store_urls': stores, 'offers_per_store': offer_count,
            'requested_total': offer_count * max(1, len(stores)),
            'requirements': dict(requirements), 'stage_attempt_limit': 8,
            'authentication': 'tester input only', 'stop_before_payment': True}


def current_stage(plan, verification):
    return next((name for name, key in STAGES if plan['requirements'].get(key) and not verification.get(key)), 'report')


def offer_snapshot(evidence, verification, events, status, blocker=''):
    return {'offer': deepcopy(evidence), 'verification': dict(verification),
            'status': status, 'blocker': blocker,
            'evidence': [dict(step=e.get('step'), at=e.get('at'), action=e.get('action'), url=e.get('url'), screenshot=e['screenshot'])
                         for e in events if e.get('screenshot')]}
