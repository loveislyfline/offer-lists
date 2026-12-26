# Offer Lists

A static, India-focused dashboard for free AI tools, referral notes, live free game giveaways, and optional tracked shopping deals.

Live site: https://loveislyfline.github.io/offer-lists/

## Files

- `sources.json` — **Curated manual entries** (edit this file to add/update directory links, descriptions, and `logo` images; `offers.json` is regenerated on every sync).
- `update.py` — Fetches live public game feeds, validates URLs and prices, deduplicates across sources, and atomically writes `offers.json`.
- `offers.json` — Generated output consumed by `index.html`.
- `index.html` — Static frontend (auto-refreshes `offers.json` every 5 minutes while the tab is visible).
- `.github/workflows/sync.yml` — Scheduled daily GitHub Actions sync (`03:30 UTC` / `09:00 IST`) and manual `workflow_dispatch` trigger.

## Automated Feeds

`update.py` uses Python 3.12 stdlib only and pulls from:

1. **Epic Games Store (India)** — Official `freeGamesPromotions` JSON endpoint (`country=IN`).
2. **CheapShark** — Public PC deals API for Steam, GOG, and Epic Games Store.
3. **GamerPower** — Free public giveaways API (attribution linked in the footer to [GamerPower](https://www.gamerpower.com)).

AI directory links and the Muse referral note are curated manually in `sources.json` and are **not** verified live. No historical prices or INR values are invented.

## Optional Shopping Feed

To track INR shopping deals, add a repository secret named `MERCHANT_FEED_URL` pointing to an authorized `https://` JSON endpoint returning an array of objects with:

- `id` (stable string)
- `title`
- `url` (`https://`)
- `price` (non-negative finite number in INR)
- `description` (optional)
- `original_price` (optional, INR)
- `image` (optional, `https://`)

Price history starts with the first successful collection (one observation per day, rolling 7-day window).

## Local Check

```bash
python3 update.py
python3 -m http.server 8000
```

Then open `http://localhost:8000` in a browser.

## Deployment Notes

- GitHub Pages is deployed from `main` / `/` (root).
- Scheduled Actions runs are best effort; you can trigger **Sync Offers** manually from the Actions tab.
- Always verify current terms, pricing, and regional eligibility at the source before claiming an offer.
