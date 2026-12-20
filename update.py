import json, urllib.request, datetime, pathlib
p=pathlib.Path('offers.json'); old=json.loads(p.read_text()) if p.exists() else {'offers':[]}; now=datetime.datetime.now(datetime.timezone.utc); day=now.date().isoformat()
base=json.loads(pathlib.Path('sources.json').read_text()); errors=[]
try:
 req=urllib.request.Request('https://www.cheapshark.com/api/1.0/deals?storeID=1&upperPrice=0&pageSize=30',headers={'User-Agent':'OfferLists/1.0'})
 with urllib.request.urlopen(req,timeout=30) as r: games=json.load(r)
 for g in games:
  if float(g['salePrice'])==0: base.append(dict(id='game-'+g['dealID'],title=g['title'],category='Free games',description='Steam deal via CheapShark; regional eligibility may vary.',url='https://www.cheapshark.com/redirect?dealID='+g['dealID'],status='Feed reported free'))
except Exception as e: errors.append(str(e));base.extend(x for x in old['offers'] if x['id'].startswith('game-'))
# Optional authorized merchant feed: JSON array of id,title,url,price (INR), description.
import os
feed=os.getenv('MERCHANT_FEED_URL')
if feed:
 try:
  with urllib.request.urlopen(feed,timeout=30) as r: products=json.load(r)
  previous={x['id']:x for x in old['offers']}
  for x in products:
   x['id']='shop-'+str(x['id']); x['category']='Shopping'; x['status']='Merchant feed'; x['price']=float(x['price']); h=previous.get(x['id'],{}).get('history',[]); h=[v for v in h if v['date']!=day and v['date']>=(now.date()-datetime.timedelta(days=6)).isoformat()]; x['history']=h+[{'date':day,'price':x['price']}];base.append(x)
 except Exception as e: errors.append(str(e));base.extend(x for x in old['offers'] if x['id'].startswith('shop-'))
p.write_text(json.dumps({'updated':now.isoformat(),'errors':errors,'offers':base},indent=2,ensure_ascii=False))
