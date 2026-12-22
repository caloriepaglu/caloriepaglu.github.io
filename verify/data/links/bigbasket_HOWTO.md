BigBasket re-check in the owner's Chrome (Claude in Chrome), started 2026-12-22, owner asked "get started with big basket".
Worklist: bigbasket_todo.json (412 pages). Results: bigbasket_live.txt, one line per page:
  pd_id|price(ld+json)|mrp(first "mrp" in __NEXT_DATA__)|w (pack)|avail_status (001=ok)|ld availability|h1
Per page: navigate in the tab, run the JS below, wait ~5 s (human pace). No login, no basket, no captcha; stop if a block page shows.
JS: (()=>{const t=document.getElementById('__NEXT_DATA__')?.textContent||'';const m=r=>(t.match(r)||[])[1];let o={};try{o=JSON.parse(document.querySelector('script[type="application/ld+json"]').textContent)[0].offers}catch(e){};return [location.pathname.split('/')[2],o.price,m(/"mrp":"([\d.]+)"/),m(/"w":"([^"]*)"/),m(/"avail_status":"(\d+)"/),(o.availability||'').split('/').pop(),(document.querySelector('h1')||{}).innerText||document.title.slice(0,60)].join('|')})()
Next index to do = line count of bigbasket_live.txt (todo order). Afterwards: turn lines into offers with ck (same checks: pack from w/h1 vs our sz, flavour in h1, in stock), recompute, audit, commit.
2026-12-22: BigBasket showed 'Access Denied' after 42 pages (~6 pages/min). Stopped; waiting for the owner.
Resumed after 45 min wait; pace ~1 page / 40 s; JS throws BLOCKED on Access Denied so the batch stops.
Results also accumulate in bigbasket.com localStorage key cp_bb (clear it when done).
2026-12-22 second run: blocked again after 37 more pages at ~1 page / 40 s (Akamai 'Access Denied'). Stopped for good per owner rules; 78 of 412 read.
