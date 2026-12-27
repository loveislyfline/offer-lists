"""Collect curated sources, PC/mobile freebies, quick-commerce & shopping deals."""

import datetime
import html
import json
import math
import os
import pathlib
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "OfferLists/1.2 (+https://github.com/loveislyfline/offer-lists)"
SOURCES_PATH = pathlib.Path("sources.json")
OFFERS_PATH = pathlib.Path("offers.json")

EPIC_FREE_URL = (
    "https://store-site-backend-static-ipv4.ak.epicgames.com/"
    "freeGamesPromotions?locale=en-US&country=IN&allowCountries=IN"
)
GAMERPOWER_GAMES_URL = "https://www.gamerpower.com/api/giveaways?type=game"
GAMERPOWER_ANDROID_URL = "https://www.gamerpower.com/api/giveaways?platform=android"
GAMERPOWER_IOS_URL = "https://www.gamerpower.com/api/giveaways?platform=ios"
DEALSMAGNET_RSS_URL = "https://www.dealsmagnet.com/feed"

CHEAPSHARK_STORES = {
    "1": "Steam",
    "7": "GOG",
    "25": "Epic Games Store",
}

SAME_DAY_MIN_DISCOUNT = 50
MAX_SHOPPING_DEALS = 65
MAX_SAME_DAY_DEALS = 30

STORE_DOMAINS = {
    "amazon": "amazon.in",
    "amazon fresh": "amazon.in",
    "flipkart": "flipkart.com",
    "flipkart minutes": "flipkart.com",
    "myntra": "myntra.com",
    "ajio": "ajio.com",
    "nykaa": "nykaa.com",
    "meesho": "meesho.com",
    "croma": "croma.com",
    "blinkit": "blinkit.com",
    "zepto": "zepto.com",
    "instamart": "swiggy.com",
    "swiggy": "swiggy.com",
    "bigbasket": "bigbasket.com",
    "jiomart": "jiomart.com",
}

HTML_TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
GIVEAWAY_SUFFIX_RE = re.compile(
    r"\s*(?:\([^)]*\))?\s*(?:key\s+)?giveaway\s*$", re.IGNORECASE
)
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
DM_PCT_RE = re.compile(r"(\d{1,3})\s*%\s*off", re.IGNORECASE)
DM_PRICE_RE = re.compile(r"offer price of\s*₹\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
DM_MRP_RE = re.compile(r"MRP:\s*₹\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
DM_STORE_RE = re.compile(r"Offer Store:\s*([^.]+?)(?:\s+Last Updated|$)", re.IGNORECASE)
DM_UPDATED_RE = re.compile(r"Last Updated on\s*([^.]+)\.?$", re.IGNORECASE)
DM_SLUG_RE = re.compile(r"-([A-Za-z0-9]{6,16})/?$")

ADULT_TERMS = (
    "delay spray",
    "ejacu",
    "condom",
    "lubricant",
    "sex toy",
    "vibrator",
    "erotic",
    "adult toy",
)
SKIP_DM_CATS = ("quiz answers", "flipkart answers", "updates")

QUICK_COMMERCE_RULES = (
    ("blinkit", "Blinkit"),
    ("zepto", "Zepto"),
    ("instamart", "Instamart"),
    ("flipkart minutes", "Flipkart Minutes"),
    ("bbnow", "BigBasket"),
    ("bb now", "BigBasket"),
    ("bigbasket", "BigBasket"),
    ("amazon fresh", "Amazon Fresh"),
    ("amazon now", "Amazon Fresh"),
    ("jiomart", "JioMart"),
)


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
    text = text.replace("\u201a", ",").replace("\u00a0", " ")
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
        if isinstance(value, str):
            value = value.replace(",", "").strip()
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


def extract_devices(platforms_text: str) -> list[str]:
    low = (platforms_text or "").lower()
    devices = []
    if any(k in low for k in ("pc", "steam", "epic", "gog", "itch", "drm-free", "windows", "mac", "linux", "stove", "vr")):
        devices.append("PC")
    if "ios" in low or "iphone" in low or "ipad" in low:
        devices.append("iOS")
    if "android" in low:
        devices.append("Android")
    return devices or ["PC"]


def fetch_bytes(url: str, accept: str = "*/*", timeout: int = 20) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_json(url: str, timeout: int = 20):
    raw = fetch_bytes(url, accept="application/json", timeout=timeout)
    return json.loads(raw.decode("utf-8"))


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
        if entry.get("platform"):
            item["platform"] = clean_text(entry["platform"], 80)
        if isinstance(entry.get("devices"), list):
            devs = [clean_text(d, 20) for d in entry["devices"] if d]
            if devs:
                item["devices"] = devs
        if entry.get("kind") in ("directory", "deal"):
            item["kind"] = entry["kind"]
        if entry.get("price_label"):
            item["price_label"] = clean_text(entry["price_label"], 30)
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
            "devices": ["PC"],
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
            "devices": ["PC"],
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


def _parse_gamerpower_list(raw, now: datetime.datetime, mobile_mode: bool = False) -> list[dict]:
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
        platforms_raw = clean_text(g.get("platforms"), 100)
        platform = " · ".join(p.strip() for p in platforms_raw.split(",") if p.strip())
        devices = extract_devices(platforms_raw)
        g_type = clean_text(g.get("type"), 30)
        is_mobile = "iOS" in devices or "Android" in devices
        is_key = "key giveaway" in raw_title.lower()
        status = "Key giveaway" if is_key else (f"Free {g_type.lower()}" if g_type and g_type.lower() != "game" else "Active giveaway")
        category = "Mobile apps" if (mobile_mode or is_mobile) else "Free games"
        item = {
            "id": f"game-gp-{gid}",
            "title": clean_game_title(raw_title),
            "category": category,
            "description": clean_text(g.get("description"), 200)
            or "Active free giveaway via GamerPower.",
            "url": link,
            "status": status,
            "source": "GamerPower",
            "devices": devices,
            "price_label": "Free",
        }
        if g_type:
            item["offer_type"] = g_type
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


def fetch_gamerpower(now: datetime.datetime) -> list[dict]:
    return _parse_gamerpower_list(fetch_json(GAMERPOWER_GAMES_URL, timeout=20), now)


def fetch_gamerpower_mobile(now: datetime.datetime) -> list[dict]:
    results = []
    for url in (GAMERPOWER_ANDROID_URL, GAMERPOWER_IOS_URL):
        results.extend(_parse_gamerpower_list(fetch_json(url, timeout=20), now, mobile_mode=True))
    return results


def merge_game_offers(candidates: list[dict]) -> list[dict]:
    """Deduplicate PC/mobile giveaways across feeds while preserving best metadata."""
    merged: list[dict] = []
    by_id: dict[str, dict] = {}
    by_key: dict[str, dict] = {}
    for item in candidates:
        oid = item.get("id")
        if not oid:
            continue
        if oid in by_id:
            existing = by_id[oid]
            _enrich_game(existing, item)
            continue
        key = normalize_title(item.get("title", ""))
        existing = by_key.get(key) if key else None
        if existing is not None:
            _enrich_game(existing, item)
            continue
        copy = dict(item)
        if isinstance(item.get("devices"), list):
            copy["devices"] = list(item["devices"])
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


def _enrich_game(existing: dict, candidate: dict) -> None:
    for field in ("worth", "ends_at", "platform", "offer_type"):
        if not existing.get(field) and candidate.get(field):
            existing[field] = candidate[field]
    if isinstance(candidate.get("devices"), list):
        devs = list(existing.get("devices") or [])
        for d in candidate["devices"]:
            if d not in devs:
                devs.append(d)
        existing["devices"] = devs
    if candidate.get("category") == "Mobile apps" and existing.get("category") != "Mobile apps":
        existing["category"] = "Mobile apps"
    new_img = candidate.get("image")
    old_img = existing.get("image", "")
    if new_img and (
        not old_img
        or ("capsule_231x87" in old_img and "capsule_231x87" not in new_img)
    ):
        existing["image"] = new_img
        if candidate.get("image_kind"):
            existing["image_kind"] = candidate["image_kind"]
    existing_desc = existing.get("description", "")
    new_desc = candidate.get("description", "")
    if new_desc and (
        not existing_desc
        or "regional eligibility may vary" in existing_desc.lower()
        or "verify eligibility before checkout" in existing_desc.lower()
    ):
        existing["description"] = new_desc


def _detect_quick_commerce(text_blob: str) -> str:
    low = text_blob.lower()
    for needle, label in QUICK_COMMERCE_RULES:
        if needle in low:
            return label
    return ""


def _detect_store(cats: list[str], desc: str, title: str) -> str:
    qc = _detect_quick_commerce(" ".join(cats) + " " + title + " " + desc)
    if qc:
        return qc
    m = DM_STORE_RE.search(desc)
    if m:
        store = clean_text(m.group(1), 40)
        if store.lower() == "blinkit":
            return "Blinkit"
        if store:
            return store
    for cat in cats:
        low = cat.lower()
        if low.endswith(" deal") and low != "offer":
            name = cat[: -len(" deal")].strip()
            if name.lower() == "blinkit":
                return "Blinkit"
            if name.lower() == "swiggy":
                return "Swiggy"
            return name
    return ""


def _append_history(item: dict, oid: str, price: float, previous: dict, day: str, cutoff: str) -> None:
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


def fetch_dealsmagnet(old_offers: list[dict], now: datetime.datetime) -> tuple[list[dict], list[dict]]:
    """Parse DealsMagnet public RSS into Same-day heavy discounts and top Shopping offers."""
    xml_bytes = fetch_bytes(
        DEALSMAGNET_RSS_URL, accept="application/rss+xml, application/xml, text/xml", timeout=20
    )
    if b"<!ENTITY" in xml_bytes or b"<!DOCTYPE" in xml_bytes:
        raise ValueError("Unsafe XML declaration rejected")
    root = ET.fromstring(xml_bytes)
    items = root.findall("./channel/item")
    previous = {x["id"]: x for x in old_offers}
    day = now.date().isoformat()
    cutoff = (now.date() - datetime.timedelta(days=6)).isoformat()

    same_day: list[dict] = []
    shopping: list[dict] = []
    seen_keys: set[str] = set()

    for elem in items:
        raw_title = elem.findtext("title") or ""
        raw_link = (elem.findtext("link") or "").strip()
        raw_desc = elem.findtext("description") or ""
        cats = [clean_text(c.text, 50) for c in elem.findall("category") if c.text]

        title = clean_text(raw_title, 150)
        desc = clean_text(raw_desc, 320)
        if not title or not is_https_url(raw_link):
            continue

        cats_low = " ".join(cats).lower()
        if any(skip in cats_low for skip in SKIP_DM_CATS):
            continue
        low_blob = (title + " " + desc).lower()
        if any(term in low_blob for term in ADULT_TERMS):
            continue

        norm_key = normalize_title(title)
        if not norm_key or norm_key in seen_keys:
            continue
        seen_keys.add(norm_key)

        m_pct = DM_PCT_RE.search(desc) or DM_PCT_RE.search(title)
        discount_pct = int(m_pct.group(1)) if m_pct else None
        if discount_pct is not None and not (1 <= discount_pct <= 100):
            discount_pct = None

        m_price = DM_PRICE_RE.search(desc)
        price = finite_non_negative(m_price.group(1)) if m_price else None
        m_mrp = DM_MRP_RE.search(desc)
        mrp = finite_non_negative(m_mrp.group(1)) if m_mrp else None
        if mrp is not None and (price is None or mrp <= price):
            mrp = None

        # Derive actual % if missing from text but price + MRP are both valid.
        if discount_pct is None and price is not None and mrp and mrp > price:
            calc = round((mrp - price) * 100 / mrp)
            if 1 <= calc <= 100:
                discount_pct = calc

        m_upd = DM_UPDATED_RE.search(desc)
        updated_note = clean_text(m_upd.group(1), 40) if m_upd else ""
        short_desc = clean_text(DM_UPDATED_RE.sub("", desc), 190)
        store = _detect_store(cats, desc, title)
        qc_app = _detect_quick_commerce(" ".join(cats) + " " + title + " " + desc)

        m_slug = DM_SLUG_RE.search(raw_link)
        slug = m_slug.group(1) if m_slug else norm_key[:20]

        if qc_app:
            # Strict heavy-discount filter for Same-day delivery tab.
            if discount_pct is None or discount_pct < SAME_DAY_MIN_DISCOUNT:
                continue
            oid = f"sd-dm-{slug}"
            item = {
                "id": oid,
                "title": title,
                "category": "Same-day",
                "description": short_desc or f"Heavy discount ({discount_pct}% off) on {qc_app}. Verify pincode availability.",
                "url": raw_link,
                "status": f"Updated {updated_note}" if updated_note else "Live heavy discount",
                "source": "DealsMagnet",
                "platform": qc_app,
                "discount_pct": discount_pct,
                "kind": "deal",
            }
            if price is not None:
                item["price"] = price
                _append_history(item, oid, price, previous, day, cutoff)
            else:
                item["price_label"] = f"{discount_pct}% OFF"
            if mrp is not None:
                item["original_price"] = mrp
            if store:
                item["store"] = store
            dom = STORE_DOMAINS.get(qc_app.lower()) or STORE_DOMAINS.get(store.lower())
            if dom:
                item["image"] = f"https://www.google.com/s2/favicons?domain={dom}&sz=128"
                item["image_kind"] = "logo"
            same_day.append(item)
            continue

        # Shopping tab: require real discount signal (numeric price or >=50% off sale announcement).
        if price is None and (discount_pct is None or discount_pct < 50):
            continue
        oid = f"shop-dm-{slug}"
        item = {
            "id": oid,
            "title": title,
            "category": "Shopping",
            "description": short_desc or "Live online shopping offer in India. Verify price and stock at checkout.",
            "url": raw_link,
            "status": f"Updated {updated_note}" if updated_note else "Live deal",
            "source": "DealsMagnet",
            "kind": "deal",
        }
        if store:
            item["platform"] = store
            item["store"] = store
            dom = STORE_DOMAINS.get(store.lower())
            if dom:
                item["image"] = f"https://www.google.com/s2/favicons?domain={dom}&sz=128"
                item["image_kind"] = "logo"
        if discount_pct is not None:
            item["discount_pct"] = discount_pct
        if price is not None:
            item["price"] = price
            _append_history(item, oid, price, previous, day, cutoff)
        elif discount_pct is not None:
            item["price_label"] = f"Up to {discount_pct}% OFF"
        if mrp is not None:
            item["original_price"] = mrp
        shopping.append(item)

    same_day.sort(
        key=lambda x: (
            0 if x.get("price") is not None else 1,
            -(x.get("discount_pct") or 0),
            x.get("title", "").lower(),
        )
    )
    shopping.sort(
        key=lambda x: (
            0 if x.get("price") is not None else 1,
            -(x.get("discount_pct") or 0),
            x.get("price") if x.get("price") is not None else float("inf"),
        )
    )
    # Keep multi-store diversity: guarantee up to 6 top deals per non-Amazon store (>=60% off) if available.
    top_shopping: list[dict] = []
    chosen_ids: set[str] = set()
    by_store: dict[str, int] = {}
    for it in shopping:
        st = (it.get("store") or "").lower()
        if st and st != "amazon" and (it.get("discount_pct") or 0) >= 60 and by_store.get(st, 0) < 6:
            top_shopping.append(it)
            chosen_ids.add(it["id"])
            by_store[st] = by_store.get(st, 0) + 1
    for it in shopping:
        if len(top_shopping) >= MAX_SHOPPING_DEALS:
            break
        if it["id"] not in chosen_ids:
            top_shopping.append(it)
            chosen_ids.add(it["id"])
    top_shopping.sort(
        key=lambda x: (
            0 if x.get("price") is not None else 1,
            -(x.get("discount_pct") or 0),
            x.get("price") if x.get("price") is not None else float("inf"),
        )
    )
    return same_day[:MAX_SAME_DAY_DEALS], top_shopping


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
            "kind": "deal",
        }
        orig = finite_non_negative(raw.get("original_price"))
        if orig is not None and orig > price:
            item["original_price"] = orig
            calc = round((orig - price) * 100 / orig)
            if 1 <= calc <= 100:
                item["discount_pct"] = calc
        image = str(raw.get("image") or "").strip()
        if is_https_url(image):
            item["image"] = image
            item["image_kind"] = "art"
        _append_history(item, oid, price, previous, day, cutoff)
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

    # 3. GamerPower PC games + Android & iOS giveaways (attribution linked in footer & README).
    gp_ok = False
    try:
        game_candidates.extend(fetch_gamerpower(now))
        gp_ok = True
    except Exception as exc:
        errors.append(f"gamerpower(games): {exc}")
    try:
        game_candidates.extend(fetch_gamerpower_mobile(now))
        gp_ok = True
    except Exception as exc:
        errors.append(f"gamerpower(mobile): {exc}")
    if not gp_ok:
        game_candidates.extend(
            x for x in old_offers if str(x.get("id", "")).startswith("game-gp-")
        )

    games_and_mobile = [
        g for g in merge_game_offers(game_candidates) if g.get("id") not in source_ids
    ]

    # 4. DealsMagnet public RSS (Same-day heavy discounts >=50% + top India shopping deals).
    same_day_deals: list[dict] = []
    dm_shopping: list[dict] = []
    try:
        same_day_deals, dm_shopping = fetch_dealsmagnet(old_offers, now)
    except Exception as exc:
        errors.append(f"dealsmagnet: {exc}")
        same_day_deals = [
            x for x in old_offers if str(x.get("id", "")).startswith("sd-dm-")
        ]
        dm_shopping = [
            x for x in old_offers if str(x.get("id", "")).startswith("shop-dm-")
        ]

    # 5. Optional authorized merchant feed (takes priority over RSS shopping deals).
    merchant_shopping: list[dict] = []
    feed_url = os.getenv("MERCHANT_FEED_URL", "").strip()
    if feed_url:
        try:
            merchant_shopping = fetch_merchant_feed(feed_url, old_offers, now)
        except Exception as exc:
            errors.append(f"merchant feed: {exc}")
            merchant_shopping = [
                x
                for x in old_offers
                if str(x.get("id", "")).startswith("shop-")
                and not str(x.get("id", "")).startswith("shop-dm-")
            ]

    combined = sources + games_and_mobile + same_day_deals + merchant_shopping + dm_shopping
    payload = {
        "updated": now.isoformat(),
        "errors": errors,
        "offers": combined,
    }
    write_json_atomic(OFFERS_PATH, payload)
    print(
        f"sources: {len(sources)}, games+mobile: {len(games_and_mobile)}, "
        f"same-day: {len(same_day_deals)}, shopping: {len(merchant_shopping) + len(dm_shopping)}, "
        f"total: {len(combined)}, errors: {errors}"
    )


if __name__ == "__main__":
    main()
