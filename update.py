import json, urllib.request, urllib.parse, datetime, pathlib, os

p = pathlib.Path('offers.json')
try:
    old = json.loads(p.read_text()) if p.exists() else {'offers': []}
except Exception:
    old = {'offers': []}
if not isinstance(old, dict) or not isinstance(old.get('offers'), list):
    old = {'offers': []}
old_offers = [x for x in old['offers'] if isinstance(x, dict) and x.get('id')]

now = datetime.datetime.now(datetime.timezone.utc)
day = now.date().isoformat()
base = json.loads(pathlib.Path('sources.json').read_text())
errors = []
seen_ids = {x.get('id') for x in base if isinstance(x, dict)}

# Free Steam games via CheapShark (public feed).
try:
    req = urllib.request.Request(
        'https://www.cheapshark.com/api/1.0/deals?storeID=1&upperPrice=0&pageSize=30',
        headers={'User-Agent': 'OfferLists/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        games = json.load(r)
    for g in games if isinstance(games, list) else []:
        try:
            if float(g.get('salePrice', -1)) != 0 or not g.get('dealID') or not g.get('title'):
                continue
        except (TypeError, ValueError):
            continue
        gid = 'game-' + str(g['dealID'])
        if gid in seen_ids:
            continue
        seen_ids.add(gid)
        base.append(dict(
            id=gid, title=str(g['title']), category='Free games',
            description='Steam deal via CheapShark; regional eligibility may vary.',
            url='https://www.cheapshark.com/redirect?dealID=' + urllib.parse.quote(str(g['dealID'])),
            status='Feed reported free'))
except Exception as e:
    errors.append('cheapshark: ' + str(e))
    base.extend(x for x in old_offers if str(x['id']).startswith('game-'))

# Optional authorized merchant feed: JSON array of id,title,url,price (INR), description.
feed = os.getenv('MERCHANT_FEED_URL')
if feed:
    if not feed.startswith('https://'):
        errors.append('merchant feed: MERCHANT_FEED_URL must be https')
        base.extend(x for x in old_offers if str(x['id']).startswith('shop-'))
    else:
        try:
            with urllib.request.urlopen(feed, timeout=30) as r:
                products = json.load(r)
            previous = {x['id']: x for x in old_offers}
            cutoff = (now.date() - datetime.timedelta(days=6)).isoformat()
            for x in products if isinstance(products, list) else []:
                try:
                    if not isinstance(x, dict) or not x.get('id') or not x.get('title'):
                        continue
                    price = float(x['price'])
                    if price < 0:
                        continue
                    url = str(x.get('url', ''))
                    if not url.startswith('https://'):
                        continue
                except (TypeError, ValueError, KeyError):
                    continue
                item = dict(x)
                item['id'] = 'shop-' + str(x['id'])
                if item['id'] in seen_ids:
                    continue
                seen_ids.add(item['id'])
                item['category'] = 'Shopping'
                item['status'] = 'Merchant feed'
                item['price'] = price
                item['url'] = url
                h = previous.get(item['id'], {}).get('history', [])
                h = [v for v in h if isinstance(v, dict)
                     and v.get('date') != day and str(v.get('date', '')) >= cutoff]
                item['history'] = h + [{'date': day, 'price': price}]
                base.append(item)
        except Exception as e:
            errors.append('merchant feed: ' + str(e))
            base.extend(x for x in old_offers if str(x['id']).startswith('shop-'))

p.write_text(json.dumps(
    {'updated': now.isoformat(), 'errors': errors, 'offers': base},
    indent=2, ensure_ascii=False))
print(f"offers: {len(base)}, errors: {errors}")
