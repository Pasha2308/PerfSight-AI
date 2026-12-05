# Coupon validation: evidence and limits

One use case within PerfSight, not the entire platform.

On 5 December 2026, two independent batches completed four transactions each: eight validations of four distinct codes. Every coupon used a fresh context, captured source terms, followed the retailer link, built a stable eligible cart, submitted the code, measured the response and reached hosted checkout delivery-address entry.

| Store/code | Tested basket | Observation in both runs |
| --- | --- | --- |
| Beardo BEARD10 | Two De-tan Har Roz Kits, Rs 1,198 | Rejected as inactive; Rs 0 savings |
| Beardo BEARDO10 | Whisky Smoke Perfume 100 ml, Rs 699 | Accepted; Rs 69.90 saved; checkout Rs 629.10 |
| mCaffeine NEW20 | Damage Repair Shampoo 250 ml, Rs 499 | Accepted; Rs 99.80 saved; checkout Rs 399.20 |
| mCaffeine GET20 | Same shampoo in a separate cart | Accepted; Rs 99.80 saved; checkout Rs 399.20 |

Local run IDs: `66a18c63-2b42-4664-9619-cac882eeb676` and `dc3ae507-2bed-45e2-9cca-f2e0a7034d86`. These identify local evidence, not publicly hosted proof. Raw reports/screenshots are deliberately excluded from source control. The release-check command packages independent reports and images into a portable ZIP.

These are historical observations, not promises about offers today. An accurately observed rejection is a useful QA result, not a working discount.

## Reporting

Advertised terms, retailer acceptance/rejection, measured coupon savings, execution blockers and unverified benefits are separate fields. Coupon savings are kept separate from MRP markdowns and other promotions. The summary is assembled from structured observations rather than unconstrained model prose. Missing mandatory evidence prevents verified status.

## Not established

- Universal store, product or account coverage.
- Payment readiness: runs stopped at delivery-address entry.
- Additional prepaid benefits or catalogue-wide promises.
- A ten-row first-five-distinct-offers-per-store audit: repeats are not distinct offers.
- A measured time-saving percentage or production reliability rate.

The Man Company has an inspected adapter but encountered security blocks and is not part of the repeatable two-store claim. General-site planning remains experimental. Layout, stock, authentication and offer changes can invalidate a path; report a blocker rather than force a verdict.

To extend coverage, inspect source identity, eligibility, product identity, stable cart quantity/total, exact coupon response and checkout state. Add bounded contracts and fixtures, then independently repeat the real flow with complete evidence.
