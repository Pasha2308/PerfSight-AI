"""Evidence completeness for coupon audits, independent of browser execution."""
from urllib.parse import urlparse


def audit_row(snapshot):
    offer = snapshot.get('offer', {})
    verification = snapshot.get('verification', {})
    source = offer.get('source_url', '')
    source_host = (urlparse(source).hostname or '').removeprefix('www.')
    proof = [item for item in snapshot.get('evidence', [])
             if item.get('screenshot') and source_host
             and (urlparse(item.get('url', '')).hostname or '').removeprefix('www.') != source_host
             and verification.get('cart_reached')
             and item.get('url') == offer.get('cart_page_url')
             and item.get('action') == 'offer_verified'
             and verification.get('coupon_result_observed')
             and verification.get('discount_result_observed')]
    verdict = offer.get('verdict', {}).get('status')
    classification = None
    if verdict == 'works_as_advertised':
        classification = 'works'
    elif verdict == 'discount_mismatch':
        classification = 'misleading'
    elif (verdict=='inactive_at_checkout' and offer.get('coupon_submitted')
          and verification.get('coupon_result_observed') and verification.get('discount_result_observed')):
        classification='fails'
    elif verdict == 'rejected' and offer.get('expected_code_discount', {}).get('eligibility_verified'):
        classification = 'fails'
    elif (snapshot.get('status') == 'untestable' and offer.get('advertised_terms')
          and (offer.get('app_only') or offer.get('new_user_only'))
          and offer.get('untestable_reason')):
        classification = 'untestable'
    missing = []
    if not source:
        missing.append('source offer URL')
    if not offer.get('advertised_terms'):
        missing.append('captured source terms')
    if not offer.get('source_captured_at'):
        missing.append('source capture timestamp')
    if not proof and classification != 'untestable':
        missing.append('merchant cart or checkout proof')
    if classification == 'untestable':
        missing.append('tester review of restriction and account eligibility')
    if classification is None:
        missing.append('verified classification or reviewed untestable reason')
    # A landing-page rejection is evidence, but does not satisfy cart proof.
    observed_result = offer.get('retailer_result', '')
    change = offer.get('observed_total_change', {})
    merchant_savings = offer.get('merchant_reported_savings', {})
    if change:
        observed_result += f" | Cart total INR {change['before']:.2f} -> INR {change['after']:.2f}; observed reduction INR {change['reduction']:.2f}. Attribution requires verification."
    if merchant_savings:
        observed_result += f" | Merchant-displayed savings INR {merchant_savings['value']:.2f}; may include existing markdowns."
    if offer.get('comparison_status'):
        observed_result += ' | ' + offer['comparison_status']
    if offer.get('cart_scope_note'):
        observed_result += ' | ' + offer['cart_scope_note']
    return {'store': source_host, 'offer': source,
            'claim': offer.get('advertised_claim', ''),
            'coupon_code': offer.get('coupon_code', ''),
            'classification': classification,
            'observed_result': observed_result.strip(' |'),
            'observed_total_change': change,
            'merchant_reported_savings': merchant_savings,
            'authenticated_cart_items': offer.get('authenticated_cart_items', []),
            'restriction_reason': offer.get('untestable_reason', ''),
            'tested_at': proof[-1].get('at') if proof else offer.get('source_captured_at'),
            'execution_status': snapshot.get('status'),
            'blocker': snapshot.get('blocker', ''),
            'proof_candidates': proof, 'missing': missing,
            'submission_ready': False}


def audit_summary(snapshots, plan=None):
    plan = plan or {}
    rows = [audit_row(item) for item in snapshots]
    requested = plan.get('requested_total', plan.get('offer_count', 1))
    stores = plan.get('store_urls', [])
    counts = {store: sum(row['offer'] == store for row in rows) for store in stores}
    identities = [(row['offer'], row['coupon_code'].upper() or row['claim'].casefold()) for row in rows]
    duplicates = len(identities) - len(set(identities))
    missing_stores = [store for store, count in counts.items() if count < plan.get('offers_per_store', 1)]
    return {'rows': rows, 'row_count': len(rows),
            'requested_rows': requested, 'store_row_counts': counts,
            'missing_stores': missing_stores, 'duplicate_rows': duplicates,
            'batch_complete': len(rows) == requested and not missing_stores and not duplicates,
            'automated_evidence_complete': len(rows) == requested and not missing_stores and not duplicates and all(not row['missing'] for row in rows),
            'submission_ready': False,
            'review_required': ['Verify merchant proof contents and device clock visibility',
                                'Verify proof links open without login',
                                'Add tester-narrated recording and written recommendation']}
