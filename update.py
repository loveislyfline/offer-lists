"""Collect curated sources, live free game feeds, and optional merchant offers."""

import datetime
import html
import json
import math
import os
import pathlib
import re
import urllib.parse
import urllib.request

USER_AGENT = "OfferLists/1.1 (+https://github.com/loveislyfline/offer-lists)"
SOURCES_PATH = pathlib.Path("sources.json")
OFFERS_PATH = pathlib.Path("offers.json")

EPIC_FREE_URL = (
    "https://store-site-backend-static-ipv4.ak.epicgames.com/"
    "freeGamesPromotions?locale=en-US&country=IN&allowCountries=IN"
)
GAMERPOWER_URL = "https://www.gamerpower.com/api/giveaways?type=game"
CHEAPSHARK_STORES = {
    "1": "Steam",
    "7": "GOG",
    "25": "Epic Games Store",
}

HTML_TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
GIVEAWAY_SUFFIX_RE = re.compile(
    r"\s*(?:\([^)]*\))?\s*(?:key\s+)?giveaway\s*$", re.IGNORECASE
)
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def is_https_url(value) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = urllib.parse.urlparse(value.strip())
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc)


def clean_text(value, max_len: int = 240) -> str:
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = HTML_TAG_RE.sub(" ", text)
    text = WS_RE.sub(" ", text).strip()
    if len(text) > max_len:
        cut = text[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
        text = (cut if len(cut) >= max_len // 2 else text[: max_len - 1]) + "…"
    return text


def clean_game_title(raw_title: str) -> str:
    title = clean_text(raw_title, max_len=120)
    stripped = GIVEAWAY_SUFFIX_RE.sub("", title).strip(" -–—:")
    return stripped or title


def normalize_title(title: str) -> str:
    return NON_ALNUM_RE.sub("", clean_game_title(title).lower())


def finite_non_negative(value):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < 0:
        return None
    return num


def parse_dt(value):
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw or raw.upper() == "N/A":
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except ValueError:
        return None


def fetch_json(url: str, timeout: int = 20):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def load_previous(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get("offers"), list):
        return []
    return [x for x in data["offers"] if isinstance(x, dict) and x.get("id")]


def load_sources(path: pathlib.Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("sources.json must contain a JSON array")
    items = []
    seen = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        oid = clean_text(entry.get("id"), 80)
        title = clean_text(entry.get("title"), 120)
        if not oid or not title or oid in seen:
            continue
        seen.add(oid)
        url = str(entry.get("url", "")).strip()
        if url and not is_https_url(url):
            url = ""
        item = {
            "id": oid,
            "title": title,
            "category": clean_text(entry.get("category"), 60) or "Other",
            "description": clean_text(entry.get("description"), 260),
            "url": url,
            "status": clean_text(entry.get("status"), 80) or "Check current terms",
        }
        image = str(entry.get("image", "")).strip()
        if is_https_url(image):
            item["image"] = image
            kind = entry.get("image_kind")
            if kind in ("logo", "art"):
                item["image_kind"] = kind
        items.append(item)
    return items


def _epic_slug(elem: dict) -> str:
    mappings = (elem.get("catalogNs") or {}).get("mappings") or []
    for mapping in mappings:
        if isinstance(mapping, dict) and mapping.get("pageType") == "productHome":
            slug = str(mapping.get("pageSlug") or "").strip()
            if slug and slug != "[]":
                return slug.split("/")[0]
    for mapping in mappings:
        if isinstance(mapping, dict):
            slug = str(mapping.get("pageSlug") or "").strip()
            if slug and slug != "[]":
                return slug.split("/")[0]
    for field in ("productSlug", "urlSlug"):
        slug = str(elem.get(field) or "").strip()
        if slug and slug != "[]" and not slug.startswith("holidaysale-mysterygame"):
            return slug.split("/")[0]
    return ""


def _epic_image(elem: dict) -> str:
    preferred = ("OfferImageWide", "DieselStoreFrontWide", "Thumbnail", "OfferImageTall")
    images = [i for i in (elem.get("keyImages") or []) if isinstance(i, dict)]
    for img_type in preferred:
        for img in images:
            if img.get("type") == img_type and is_https_url(img.get("url")):
                return img["url"].strip()
    for img in images:
        if is_https_url(img.get("url")):
            return img["url"].strip()
    return ""


def fetch_epic_free(now: datetime.datetime) -> list[dict]:
    data = fetch_json(EPIC_FREE_URL, timeout=20)
    elements = (
        data.get("data", {})
        .get("Catalog", {})
        .get("searchStore", {})
        .get("elements", [])
    )
    offers = []
    for elem in elements if isinstance(elements, list) else []:
        if not isinstance(elem, dict):
            continue
        promos = (elem.get("promotions") or {}).get("promotionalOffers") or []
        active_end = None
        for group in promos:
            if not isinstance(group, dict):
                continue
            for promo in group.get("promotionalOffers") or []:
                if not isinstance(promo, dict):
                    continue
                discount = (promo.get("discountSetting") or {}).get("discountPercentage")
                start_dt = parse_dt(promo.get("startDate"))
                end_dt = parse_dt(promo.get("endDate"))
                if discount == 0 and start_dt and end_dt and start_dt <= now < end_dt:
                    active_end = end_dt
                    break
            if active_end:
                break
        if not active_end:
            continue
        slug = _epic_slug(elem)
        title = clean_text(elem.get("title"), 120)
        if not slug or not title:
            continue
        url = "https://store.epicgames.com/en-US/p/" + urllib.parse.quote(slug, safe="")
        desc = clean_text(elem.get("description"), 220)
        if not desc or normalize_title(desc) == normalize_title(title):
            desc = "Free to claim on Epic Games Store (India). Verify eligibility before checkout."
        item = {
            "id": "epic-free-" + slug,
            "title": title,
            "category": "Free games",
            "description": desc,
            "url": url,
            "status": "Free on Epic Games",
            "source": "Epic Games Store",
            "platform": "PC · Epic Games Store",
            "price_label": "Free",
            "ends_at": active_end.isoformat(),
        }
        image = _epic_image(elem)
        if image:
            item["image"] = image
            item["image_kind"] = "art"
        offers.append(item)
    return offers


def fetch_cheapshark_store(store_id: str, store_name: str) -> list[dict]:
    url = (
        f"https://www.cheapshark.com/api/1.0/deals"
        f"?storeID={store_id}&upperPrice=0&onSale=1&pageSize=30"
    )
    games = fetch_json(url, timeout=15)
    offers = []
    for g in games if isinstance(games, list) else []:
        if not isinstance(g, dict):
            continue
        sale_price = finite_non_negative(g.get("salePrice"))
        if sale_price != 0 or not g.get("dealID") or not g.get("title"):
            continue
        # CheapShark already URL-encodes dealID (%2B, %2F, %3D); unquote first to avoid double-encoding.
        raw_deal = urllib.parse.unquote(str(g["dealID"]))
        safe_deal = urllib.parse.quote(raw_deal, safe="")
        stable_id = clean_text(g.get("gameID"), 40) or safe_deal[:20]
        item = {
            "id": f"game-cs-{store_id}-{stable_id}",
            "title": clean_text(g.get("title"), 120),
            "category": "Free games",
            "description": f"{store_name} deal via CheapShark; regional eligibility may vary.",
            "url": f"https://www.cheapshark.com/redirect?dealID={safe_deal}",
            "status": "Feed reported free",
            "source": "CheapShark",
            "platform": f"PC · {store_name}",
            "price_label": "Free",
        }
        normal = finite_non_negative(g.get("normalPrice"))
        if normal and normal > 0:
            item["worth"] = f"${normal:.2f}"
        thumb = str(g.get("thumb") or "").strip()
        if is_https_url(thumb):
            item["image"] = thumb
            item["image_kind"] = "art"
        offers.append(item)
    return offers


def fetch_gamerpower(now: datetime.datetime) -> list[dict]:
    raw = fetch_json(GAMERPOWER_URL, timeout=20)
    offers = []
    cutoff = now - datetime.timedelta(days=1)
    for g in raw if isinstance(raw, list) else []:
        if not isinstance(g, dict):
            continue
        if str(g.get("status") or "").strip().lower() != "active":
            continue
        gid = g.get("id")
        raw_title = str(g.get("title") or "").strip()
        link = str(g.get("open_giveaway_url") or g.get("gamerpower_url") or "").strip()
        if not gid or not raw_title or not is_https_url(link):
            continue
        end_dt = parse_dt(g.get("end_date"))
        if end_dt and end_dt < cutoff:
            continue
        platforms_raw = clean_text(g.get("platforms"), 80)
        platform = " · ".join(p.strip() for p in platforms_raw.split(",") if p.strip())
        is_key = "key giveaway" in raw_title.lower()
        item = {
            "id": f"game-gp-{gid}",
            "title": clean_game_title(raw_title),
            "category": "Free games",
            "description": clean_text(g.get("description"), 200)
            or "Active free game giveaway via GamerPower.",
            "url": link,
            "status": "Key giveaway" if is_key else "Active giveaway",
            "source": "GamerPower",
            "price_label": "Free",
        }
        if platform:
            item["platform"] = platform
        worth = clean_text(g.get("worth"), 20)
        if worth and worth.upper() != "N/A" and worth[0] in "$€£₹":
            item["worth"] = worth
        if end_dt:
            item["ends_at"] = end_dt.isoformat()
        image = str(g.get("image") or g.get("thumbnail") or "").strip()
        if is_https_url(image):
            item["image"] = image
            item["image_kind"] = "art"
        offers.append(item)
    return offers


def merge_game_offers(candidates: list[dict]) -> list[dict]:
    """Deduplicate game offers across feeds while keeping best metadata."""
    merged: list[dict] = []
    by_id: dict[str, dict] = {}
    by_key: dict[str, dict] = {}
    for item in candidates:
        oid = item.get("id")
        if not oid or oid in by_id:
            continue
        key = normalize_title(item.get("title", ""))
        existing = by_key.get(key) if key else None
        if existing is not None:
            for field in ("worth", "ends_at", "platform"):
                if not existing.get(field) and item.get(field):
                    existing[field] = item[field]
            new_img = item.get("image")
            old_img = existing.get("image", "")
            if new_img and (
                not old_img
                or ("capsule_231x87" in old_img and "capsule_231x87" not in new_img)
            ):
                existing["image"] = new_img
                if item.get("image_kind"):
                    existing["image_kind"] = item["image_kind"]
            # Prefer richer GamerPower descriptions over generic placeholder text.
            existing_desc = existing.get("description", "")
            new_desc = item.get("description", "")
            if (
                new_desc
                and (
                    not existing_desc
                    or "regional eligibility may vary" in existing_desc.lower()
                    or "verify eligibility before checkout" in existing_desc.lower()
                )
            ):
                existing["description"] = new_desc
            continue
        copy = dict(item)
        by_id[oid] = copy
        if key:
            by_key[key] = copy
        merged.append(copy)

    def sort_key(offer: dict):
        is_epic_official = 0 if offer.get("source") == "Epic Games Store" else 1
        end_dt = parse_dt(offer.get("ends_at"))
        has_end = 0 if end_dt else 1
        end_ts = end_dt.timestamp() if end_dt else float("inf")
        return (is_epic_official, has_end, end_ts, offer.get("title", "").lower())

    merged.sort(key=sort_key)
    return merged


def fetch_merchant_feed(
    feed_url: str, old_offers: list[dict], now: datetime.datetime
) -> list[dict]:
    if not is_https_url(feed_url):
        raise ValueError("MERCHANT_FEED_URL must be a valid https URL")
    products = fetch_json(feed_url, timeout=30)
    previous = {x["id"]: x for x in old_offers}
    day = now.date().isoformat()
    cutoff = (now.date() - datetime.timedelta(days=6)).isoformat()
    offers = []
    seen = set()
    for raw in products if isinstance(products, list) else []:
        if not isinstance(raw, dict):
            continue
        rid = clean_text(raw.get("id"), 80)
        title = clean_text(raw.get("title"), 160)
        price = finite_non_negative(raw.get("price"))
        url = str(raw.get("url") or "").strip()
        if not rid or not title or price is None or not is_https_url(url):
            continue
        oid = "shop-" + rid
        if oid in seen:
            continue
        seen.add(oid)
        item = {
            "id": oid,
            "title": title,
            "category": "Shopping",
            "description": clean_text(raw.get("description"), 240),
            "url": url,
            "price": price,
            "status": "Merchant feed",
            "source": "Merchant feed",
        }
        orig = finite_non_negative(raw.get("original_price"))
        if orig is not None and orig > price:
            item["original_price"] = orig
        image = str(raw.get("image") or "").strip()
        if is_https_url(image):
            item["image"] = image
            item["image_kind"] = "art"
        hist_raw = previous.get(oid, {}).get("history", [])
        hist = []
        for entry in hist_raw if isinstance(hist_raw, list) else []:
            if not isinstance(entry, dict):
                continue
            d = str(entry.get("date") or "").strip()
            p = finite_non_negative(entry.get("price"))
            if d and d != day and d >= cutoff and p is not None:
                hist.append({"date": d, "price": p})
        hist.sort(key=lambda e: e["date"])
        hist.append({"date": day, "price": price})
        item["history"] = hist
        offers.append(item)
    return offers


def write_json_atomic(path: pathlib.Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def main() -> None:
    now = datetime.datetime.now(datetime.timezone.utc)
    old_offers = load_previous(OFFERS_PATH)
    sources = load_sources(SOURCES_PATH)
    source_ids = {x["id"] for x in sources}
    errors: list[str] = []
    game_candidates: list[dict] = []

    # 1. Official Epic Games Store India free games feed.
    try:
        game_candidates.extend(fetch_epic_free(now))
    except Exception as exc:
        errors.append(f"epic: {exc}")
        game_candidates.extend(
            x for x in old_offers if str(x.get("id", "")).startswith("epic-free-")
        )

    # 2. CheapShark free PC deals (Steam, GOG, Epic Games Store).
    for store_id, store_name in CHEAPSHARK_STORES.items():
        prefix = f"game-cs-{store_id}-"
        try:
            game_candidates.extend(fetch_cheapshark_store(store_id, store_name))
        except Exception as exc:
            errors.append(f"cheapshark({store_name}): {exc}")
            game_candidates.extend(
                x for x in old_offers if str(x.get("id", "")).startswith(prefix)
            )

    # 3. GamerPower active game giveaways (attribution link in site footer & README).
    try:
        game_candidates.extend(fetch_gamerpower(now))
    except Exception as exc:
        errors.append(f"gamerpower: {exc}")
        game_candidates.extend(
            x for x in old_offers if str(x.get("id", "")).startswith("game-gp-")
        )

    # Preserve legacy game-* entries only if all three live feeds failed.
    if not game_candidates:
        game_candidates.extend(
            x
            for x in old_offers
            if str(x.get("id", "")).startswith("game-")
            and not str(x.get("id", "")).startswith(("game-cs-", "game-gp-"))
        )

    games = [
        g for g in merge_game_offers(game_candidates) if g.get("id") not in source_ids
    ]

    # 4. Optional authorized merchant feed (INR shopping deals + 7-day history).
    shopping: list[dict] = []
    feed_url = os.getenv("MERCHANT_FEED_URL", "").strip()
    if feed_url:
        try:
            shopping = fetch_merchant_feed(feed_url, old_offers, now)
        except Exception as exc:
            errors.append(f"merchant feed: {exc}")
            shopping = [
                x for x in old_offers if str(x.get("id", "")).startswith("shop-")
            ]

    combined = sources + games + shopping
    payload = {
        "updated": now.isoformat(),
        "errors": errors,
        "offers": combined,
    }
    write_json_atomic(OFFERS_PATH, payload)
    print(
        f"sources: {len(sources)}, games: {len(games)}, "
        f"shopping: {len(shopping)}, total: {len(combined)}, errors: {errors}"
    )


if __name__ == "__main__":
    main()
