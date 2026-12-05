# Contributing and troubleshooting

Clone or download the repository, open the root folder in your editor and follow the README's two-terminal setup. Select `.venv` as the Python interpreter and use `npm ci` in `frontend`.

Keep performance testing, basic browser checks and general AI QA separate from supported coupon transactions. Add bounded retailer contracts rather than scattered guesses in the general planner. Preserve tester-input pauses and quit-run behavior. Do not introduce automatic OTPs, credential guessing or payment actions to make a run appear complete.

Run the README's focused regression suite for browser changes and `npm run build` for frontend changes. Clearly distinguish local fixtures, live external testing and simulated metrics.

| Problem | Check |
| --- | --- |
| Dependency installation fails | Use Python 3.11 in a fresh environment; scientific libraries are pinned. |
| Chromium executable missing | Install Playwright Chromium with the same interpreter that runs the backend. |
| Browser fails on Linux | Install Playwright system dependencies with `install --with-deps chromium`. |
| Frontend cannot reach API | Backend must be on port 8000; inspect `/api/health`. |
| Login fails after cloning | Register your own local account; developer accounts are not distributed. |
| AI planner fails | Configure your own provider/key/available model. Supported coupon mode needs no key. |
| Retailer requires authentication or blocks access | Use the tester-input flow when permitted, or stop and report blocked. |
| Active saved run cannot resume after restart | Browser sessions live in memory; start a new run. Saved evidence remains readable. |
| Shared links only work locally | Export the ZIP or separately host reviewed, redacted evidence. |
| Load metrics appear without an installed engine | Check simulation fallback; install a real engine before measuring. |

Do not commit environments, tokens, databases, private HAR traffic, OTPs, generated screenshots or application correspondence. Review exported privacy masks before sharing. If a real credential entered history, revoke it at its provider: a later file deletion does not remove past exposure.

The development server needs a separate security review before public deployment, covering route authentication, artifact access, secret handling, allowed targets, resource limits and isolation.
