"""Source inventory in DOM order. Collection never invokes a retailer CTA."""
from urllib.parse import urljoin


def collect_inventory(page):
    cards = page.locator('.gc-box').evaluate_all(r'''cards=>cards.map((card,index)=>({
      position:index+1,
      merchant:card.getAttribute('data-merchant')||'',
      suggested:card.getAttribute('data-gcpn-type')==='Suggested'||!!card.closest('.suggested-coupons-boxes'),
      claim:(card.querySelector('.title')?.innerText||'').trim(),
      code:card.querySelector('[data-code]')?.getAttribute('data-code')||'',
      detail:card.querySelector('a[href*="/coupon-codes/"]')?.getAttribute('href')||'',
      text:(card.innerText||'').trim().slice(0,6000)
    }))''')
    seen = set()
    result = []
    for card in cards:
        if card.get('suggested'):
            result.append({'position':card['position'], 'claim':card['claim'],
                           'code':card['code'], 'detail_url':'', 'source_url':page.url,
                           'visible_terms':card['text'], 'merchant':card.get('merchant',''),
                           'duplicate':False, 'excluded':True,
                           'exclusion_reason':'Suggested offer from another merchant', 'distinct_position':None})
            continue
        code = card['code'].strip()
        detail = urljoin(page.url, card['detail']) if card['detail'] else ''
        identity = ('code', code.upper()) if code else ('detail', detail) if detail else ('claim', card['claim'].casefold())
        if not identity[1]:
            continue
        duplicate = identity in seen
        seen.add(identity)
        result.append({'position': card['position'], 'claim': card['claim'],
                       'code': code, 'detail_url': detail, 'source_url': page.url,
                       'visible_terms': card['text'], 'duplicate': duplicate,
                       'merchant':card.get('merchant',''), 'excluded':False,
                       'distinct_position': None if duplicate else sum(not row['duplicate'] and not row.get('excluded') for row in result)+1})
    return result
