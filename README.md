# Offer Lists

A static, India-focused dashboard for **same-day heavy discounts**, **best online shopping deals**, **PC, iPhone & Android freebies**, and **free AI tools**.

Live site: https://loveislyfline.github.io/offer-lists/

## Tabs & Sections

- **All (Home)** — Curated shelves surfacing Same-day heavy discounts (with official minutes-app strip), iPhone & Android offers, PC free games, top India shopping deals, and free AI/services right on the main page.
- **Same-day** — Quick-commerce & minutes delivery deals (Blinkit, Zepto, Swiggy Instamart, Flipkart Minutes, BigBasket bbnow, Amazon Fresh / Now, JioMart). Live feed deals are strictly filtered to **50%+ off**, paired with clearly labeled official app links since live cart pricing varies by pincode.
- **Shopping** — Top live INR shopping offers across India (Amazon, Flipkart, Myntra, and more) with discount %, MRP savings, store filters, and optional `MERCHANT_FEED_URL` support.
- **Mobile apps** — Live iPhone (iOS) & Android giveaways alongside official Epic Games Mobile, App Store Games (India), and Google Play Games links.
- **Free games** — Live PC giveaways across Epic Games Store, GOG, Steam, and Itch.io.
- **Free AI / Free services / Referral** — Manually curated directory entries from `sources.json`.

## Files

- `sources.json` — **Curated manual entries** (edit this file for directory links, mobile store links, minutes-app links, and logos; `offers.json` is regenerated on every sync).
- `update.py` — Collects all public feeds, applies strict URL/price/XML safety checks, filters Same-day deals to `≥50% off`, deduplicates across feeds, tracks rolling 7-day INR price history, and atomically writes `offers.json`.
- `offers.json` — Generated data consumed by `index.html`.
- `index.html` — Static frontend (auto-refreshes `offers.json` every 5 minutes while visible).
- `.github/workflows/sync.yml` — Scheduled daily GitHub Actions sync (`03:30 UTC` / `09:00 IST`) and manual `workflow_dispatch`.

## Automated Feeds

`update.py` uses Python 3.12 stdlib only and pulls from:

1. **Epic Games Store (India)** — Official `freeGamesPromotions` JSON endpoint (`country=IN`).
2. **CheapShark** — Public PC deals API for Steam, GOG, and Epic Games Store.
3. **GamerPower** — Free public giveaways API for PC, **iOS**, and **Android** (attribution linked in footer to [GamerPower](https://www.gamerpower.com)).
4. **DealsMagnet RSS** — Public RSS feed (`https://www.dealsmagnet.com/feed`) powering live India **Shopping** deals and **Same-day** heavy-discount (`≥50% off`) offers (attribution linked in footer to [DealsMagnet](https://www.dealsmagnet.com)).

AI directory links, Muse referral note, official mobile store links, and minutes-app links are maintained in `sources.json`. No historical prices or INR values are invented. Live quick-commerce app carts are not scraped.

## Optional Private Shopping Feed

Set repository secret `MERCHANT_FEED_URL` to an authorized `https://` JSON endpoint returning objects with `id`, `title`, `url` (`https://`), `price` (INR), and optional `original_price`, `description`, `image`.

## Local Check

```bash
python3 update.py
python3 -m http.server 8000
```

Open `http://localhost:8000` in your browser.
