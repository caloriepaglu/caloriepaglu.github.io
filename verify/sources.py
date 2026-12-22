"""Two-source check (SOP P6): find, load and judge every shop listing of every product.

    python3 verify/sources.py match        # search cards -> candidate listing URLs  -> data/links/sources_urls.json
    python3 verify/fetch.py --urls verify/data/links/sources_urls.json --exclude bigbasket   # load them
    python3 verify/sources.py judge        # every listing through add_prices.decide()  -> out/sources.csv, out/sources.json
    python3 verify/sources.py judge --apply   # apply the decisions (logged in fixes_log.csv)

Search rows: per product (Amazon, Flipkart: data/search/all*.jsonl) and per brand (Zepto, Blinkit: data/search/brand*.jsonl;
their search only finds a product when every word matches, so we list a brand's whole range and match here).

A listing is a CONFIRMED SOURCE when add_prices.decide() accepts it: page loaded with a price, in stock, brand + name +
flavour on the listing, pack size known, not assorted, not a deep discount, price per 100 g within range.

Product status:
  verified        2+ confirmed sources on different shops (brand site counts as a shop)
  verified_1shop  1 confirmed source, and the nutrition was read from the pack label (the second source, SOP option 2)
  hold            no confirmed source (price is removed until one is found)
BigBasket listings cannot be loaded (bot block): a BigBasket offer is kept only when a confirmed source sells the same
pack size with the same MRP (within 5 %).
"""
import csv, glob, json, os, re, statistics, sys, time
from collections import Counter, defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib, labels
import add_prices as AP
from match_search import best_cards, PLAT
from reconcile import flavour_conflict
from rapidfuzz import fuzz

HERE = os.path.dirname(os.path.abspath(__file__))
S = os.path.join(HERE, 'data', 'search')
TODAY = date.today().isoformat()


FORMS = {'mini': {'minis'}, 'minis': {'mini'}, 'bites': {'bite', 'bytes'}, 'bytes': {'bites'}, 'cup': {'tub'}, 'sachet': set(), 'combo': set()}
KINDS = ['powder', 'whey', 'mix', 'gainer', 'isolate', 'capsules', 'tablets']
PACKN = re.compile(r'(?:pack of|set of|combo of)\s*([2-9]|\d\d)\b|\b([2-9])\s*x\s*\d|\*\s*pack of', re.I)
REVIEW = json.load(open(os.path.join(HERE, 'data', 'fill', 'sources_review.json')))
QTY = re.compile(r'(\d+(?:\.\d+)?)\s*(g|gm|gms|grams?|kg|ml|l|ltr)\b(?!\s*(?:of\s+)?(?:\w+\s+)?(?:protein|fib(?:er|re)|sugar|carb|fat|caffeine|per))', re.I)
MULTI = re.compile(r'pack of \d|\d\s*packs?\b|[x*]\s*\d\b|\b\d\s*[x*]', re.I)


OWNER_STOP = set('buy online price india delivery instant at in best rs the with and of for pack zepto blinkit amazon flipkart'.split())


def owner_toks(t):
    return ' '.join(w for w in lib.norm(t).split() if w not in OWNER_STOP and not re.match(r'^\d+(g|gm|ml|kg)?$', w))


CAUSE = re.compile(r'identity|flavour|variant|median|deep discount|pack [\d.]+ < serving|multipack|different (pack form|kind)|fits a\d|assorted|rejected by review|but price taken|duplicate')


def rows(prefix):
    out = defaultdict(list)
    for p in sorted(glob.glob(os.path.join(S, prefix + '*.jsonl'))):
        for l in open(p):
            r = json.loads(l)
            if r['cards']:
                out[r['key']].append(r)
    return out


def bkey(b):
    return re.sub(r'\(.*?\)', '', b).strip()


def match():
    d = lib.load()
    per = rows('all')
    brand = rows('brand')
    known = {o['url'] for x in d for o in (x.get('offs') or [])} | {w['url'] for x in d for w in (x.get('w') or [])}
    urls, found = {}, Counter()
    for x in d:
        rs = per.get(x['id'], []) + brand.get('brand:' + bkey(x['b']), []) + brand.get('brand+:' + bkey(x['b']), [])
        if not rs:
            continue
        target = f"{x['nm']} {x.get('v') or ''}"
        for h in best_cards(rs, target, x['b'], x.get('v'), x['nm']):
            u = h['url']
            found[h['site']] += 1
            if u in known:
                continue
            e = urls.setdefault(u, {'url': u, 'platform': PLAT[h['site']], 'ids': [], 'why': []})
            e['ids'].append(x['id']); e['why'].append(f"{x['id']}: card '{h['card'][:80]}' score {h['score']:.0f}")
    out = os.path.join(HERE, 'data', 'links', 'sources_urls.json')
    json.dump(list(urls.values()), open(out, 'w'), indent=0, ensure_ascii=False)
    print('matches per site', dict(found), '| new URLs to load:', len(urls), '| shared by >1 product:', sum(1 for e in urls.values() if len(e['ids']) > 1))


def judge(apply=False):
    d = lib.load()
    L = labels.latest_listings()
    led = json.load(open(os.path.join(HERE, 'ledger.json')))
    cand = defaultdict(list)
    for e in json.load(open(os.path.join(HERE, 'data', 'links', 'sources_urls.json'))):
        for i in e['ids']:
            cand[i].append({'url': e['url'], 'p': e['platform']})
    AP.SIBS, AP.PRICED = {}, {}
    for x in d:
        for o in x.get('offs') or []:
            AP.PRICED.setdefault(o['url'], []).append(x['id'])
    # a search card matched to several of our products (usually sister flavours): now that the page is loaded,
    # give it only to the product whose name + flavour best fits the live title, if that one is a clear winner
    byid = {x['id']: x for x in d}
    for e in json.load(open(os.path.join(HERE, 'data', 'links', 'sources_urls.json'))):
        if len(e['ids']) < 2:
            continue
        r = L.get(e['url']) or {}
        title = lib.norm(' '.join(filter(None, [r.get('title'), r.get('variant')])))
        sc = []
        for i in e['ids']:
            t = f"{byid[i]['nm']} {byid[i].get('v') or ''}"
            ex, mi = flavour_conflict(t, title)
            sc.append((-(len(ex) + len(mi)), fuzz.token_set_ratio(lib.norm(t), title), i))
        sc.sort(reverse=True)
        if title and sc[0][:2] > sc[1][:2] and sc[0][0] == 0:
            for _, _, i in sc[1:]:
                cand[i] = [c for c in cand[i] if c['url'] != e['url']]
        else:
            AP.SIBS[e['url']] = e['ids']
    meds = defaultdict(list)
    for x in d:
        if x.get('ppu'):
            meds[(x['c'], x['u'])].append(x['ppu'])
    meds = {k: statistics.median(v) for k, v in meds.items() if len(v) >= 3}
    global BYB
    BYB = defaultdict(list)
    for y in d:
        BYB[(y['b'], y['c'])].append(y)
    table, status = [], Counter()
    plans = {}
    for x in d:
        listings = [{'url': o['url'], 'p': o['p'], '_old': o} for o in x.get('offs') or []] + \
                   [{'url': w['url'], 'p': w['p']} for w in x.get('w') or [] if w.get('k') == 'link'] + cand.get(x['id'], [])
        seen, conf, notes = set(), [], []
        bad, prev, n0 = [], None, 0
        for w in listings + [None]:
            if prev is not None and any(CAUSE.search(n) for n in notes[n0:]):
                bad.append(prev['url'])     # rejected for a concrete reason (not just "could not read")
            prev, n0 = w, len(notes)
            if w is None:
                break
            if w['url'] in seen:
                continue
            seen.add(w['url'])
            if 'bigbasket.com' in w['url']:
                notes.append('BigBasket: cannot load (bot block)'); continue
            r = L.get(w['url'])
            if not r:
                notes.append(f"{w['p']}: not loaded"); continue
            if time.time() - (r.get('ts') or 0) > 7 * 86400:   # SOP P1: live page loaded within 7 days
                notes.append(f"{w['p']}: page older than 7 days"); continue
            if r.get('status') != 'ok' or not r.get('price'):
                notes.append(f"{w['p']}: {r.get('status')}"); continue
            # decide() refuses a URL already priced on THIS product only via PRICED of others; fine
            if w['url'] in REVIEW.get(x['id'], {}).get('reject', []):
                notes.append(f"{w['p']}: rejected by review ({REVIEW[x['id']]['why']})"); continue
            title = ' '.join(filter(None, [r.get('title'), r.get('variant')]))
            ours = lib.norm(f"{x['nm']} {x.get('v') or ''}").split()
            live = lib.norm(title).split()
            form = [f for f in FORMS if (f in live) != (f in ours) and not FORMS[f] & set(ours if f in live else live)]
            if form:
                notes.append(f"{w['p']}: different pack form ({', '.join(form)})"); continue
            if re.search(r'party pack|assorted|variety|mixed flavou?rs?|sampler|trial pack', title, re.I) and not re.search(r'assorted|variety|mix', x['nm'] + ' ' + (x.get('v') or ''), re.I):
                notes.append(f"{w['p']}: assorted pack"); continue
            kind = [k for k in KINDS if k in lib.norm(title).split() and k not in ours]
            if kind:
                notes.append(f"{w['p']}: listing is a different kind of product ({', '.join(kind)})"); continue
            qs = {float(q) * (1000 if u.lower() in ('kg', 'l', 'ltr') else 1) for q, u in QTY.findall(title)}
            c, why = AP.decide(x, w, r, meds.get((x['c'], x['u'])))
            if c and not w.get('_old') and w.get('k') != 'link':
                # a newly found page must fit this product at least as well as any other product of the brand
                live = owner_toks(title + ' ' + (c.get('_variant') or ''))
                sc = {y['id']: fuzz.token_sort_ratio(owner_toks(y['nm'] + ' ' + (y.get('v') or '')), live) for y in BYB[(x['b'], x['c'])]}
                best = max(sc, key=sc.get)
                if best != x['id'] and sc[best] >= sc[x['id']] + 8:
                    notes.append(f"{w['p']}: page fits {best} better ({sc[best]:.0f} vs {sc[x['id']]:.0f})"); continue
            if c:   # every flavour word we name must be on the listing (title + the option priced)
                ex_, miss = flavour_conflict(f"{x['nm']} {x.get('v') or ''}", title + ' ' + (c.get('_variant') or ''))
                if miss:
                    notes.append(f"{w['p']}: flavour {miss} not on listing"); continue
            pk = PACKN.search(title)
            if c and pk and c.get('_ev') != 'net_qty' and len(qs) == 1 and abs(c['sz'] - next(iter(qs))) < 1:
                notes.append(f"{w['p']}: '{pk.group(0)}' but price taken for one {c['sz']:g} pack"); continue
            if c and len(qs) > 1 and MULTI.search(title):
                # "65g x 6 | 390g": fine when our size is the total and the total is a whole number of units
                top = max(qs)
                if not (abs(c['sz'] - top) / top < 0.03 and any(abs(top / q - round(top / q)) < 0.05 for q in qs if q < top)):
                    notes.append(f"{w['p']}: multipack title with sizes {sorted(qs)}, price taken for {c['sz']:g}"); continue
            if c:
                c['_fetched'] = r.get('fetched_at'); conf.append(c)
            else:
                notes.append(f"{w['p']}: {why}")
        # pack size must be printed (net qty / title / 1mg pack weight); "N bars x our serving" is a guess -> only as support
        printed = [c for c in conf if c.get('_ev') in ('net_qty', 'title', '1mg pack weight') or (c.get('_ev') or '').startswith('1mg ')]
        guessed = [c for c in conf if c not in printed]
        for c in guessed:   # "N bars x our serving": only when a printed-size source gives the same price per 100 g
            if any(0.77 <= c['per'] / q['per'] <= 1.3 for q in printed):
                printed.append(c)
            else:
                notes.append(f"{c['p']}: pack size only guessed ({c['_ev']})")
        # one offer per page (brand sites list one page under several ?sku_id= links)
        conf, seen_pg = [], set()
        for c in sorted(printed, key=lambda c: c['per']):
            k = (c['url'].split('?')[0], c['sz'], c['pr'])
            if k not in seen_pg:
                seen_pg.add(k); conf.append(c)
        # sources must agree: per-100 g within 1.6x of the median, else the product needs a look
        conflict = False
        if len(conf) >= 2:
            lo, hi = min(c['per'] for c in conf), max(c['per'] for c in conf)
            same = [(a_, b_) for k, a_ in enumerate(conf) for b_ in conf[k + 1:] if abs(a_['sz'] - b_['sz']) / max(a_['sz'], b_['sz']) < 0.05]
            # same pack: price within 1.6x (deals happen); different packs: bulk is cheaper, but not 2.5x
            if any(max(a_['pr'], b_['pr']) / min(a_['pr'], b_['pr']) > 1.6 for a_, b_ in same) or hi / lo > 2.5:
                conflict = True
                notes.append('sources disagree: ' + ', '.join(f"{c['p']} Rs{c['pr']:g}/{c['sz']:g}" for c in conf))
        shops = {c['p'] for c in conf}
        cur = [o['per'] for o in x.get('offs') or []]
        if len(shops) == 1 and cur and not REVIEW.get(x['id'], {}).get('ok') and not (0.5 <= min(c['per'] for c in conf) / min(cur) <= 2):
            conflict = True
            notes.append(f"one source, price per 100 {min(c['per'] for c in conf):.0f} vs ours {min(cur):.0f}")
        label = (led.get(x['id'], {}).get('nutrition') or {}).get('status', '')
        nut_from_label = bool(re.search(r'verified|corrected', label)) or bool(re.search(r'pack label|label-read|pack image', x.get('ns') or ''))
        st = 'conflict' if conflict else 'verified' if len(shops) >= 2 else ('verified_1shop' if shops and nut_from_label else ('one_shop_no_label' if shops else 'hold'))
        # BigBasket offers survive only when a confirmed source has the same pack and MRP
        keep_bb = []
        for o in x.get('offs') or []:
            if 'bigbasket.com' not in o['url']:
                continue
            ok = any(abs(c['sz'] - o['sz']) / o['sz'] < 0.03 and c.get('mrp') and o.get('mrp') and abs(c['mrp'] - o['mrp']) / c['mrp'] <= 0.05 for c in conf)
            if ok:
                keep_bb.append(o['url'])
        status[st] += 1
        plans[x['id']] = {'status': st, 'confirmed': conf, 'keep_bb': keep_bb, 'notes': notes, 'bad': bad}
        table.append(dict(id=x['id'], brand=x['b'], name=x['nm'], status=st, shops=','.join(sorted(shops)),
                          confirmed='; '.join(f"{c['p']} Rs{c['pr']:g}/{c['sz']:g}{x['u']} mrp {c.get('mrp')}" for c in conf),
                          current='; '.join(f"{o['p']} Rs{o['pr']:g}/{o['sz']:g}" for o in x.get('offs') or []),
                          kept_bigbasket=len(keep_bb), problems=' | '.join(notes)[:400]))
    os.makedirs(os.path.join(HERE, 'out'), exist_ok=True)
    with open(os.path.join(HERE, 'out', 'sources.csv'), 'w', newline='') as f:
        wr = csv.DictWriter(f, fieldnames=list(table[0])); wr.writeheader(); wr.writerows(table)
    json.dump(plans, open(os.path.join(HERE, 'out', 'sources.json'), 'w'), indent=0, ensure_ascii=False, default=str)
    print(dict(status))
    if apply:
        apply_plans(d, plans)


def apply_plans(d, plans):
    """offers := confirmed sources (+ BigBasket offers backed by one). Products with none keep no price (held)."""
    log = []
    for x in d:
        p = plans[x['id']]
        old = x.get('offs') or []
        new = []
        for c in p['confirmed']:
            o = {k: v for k, v in c.items() if not k.startswith('_')}
            if o.get('mrp') is None:
                o.pop('mrp', None)
            o['ck'] = TODAY          # price confirmed on a live page today (shown as "checked <date>")
            new.append(o)
        new += [dict(o, ck=TODAY) for o in old if o['url'] in p['keep_bb']]
        if not new:                  # owner's choice 2026-12-22: keep the last price, shown as "not re-checked"
            new = [{k: v for k, v in o.items() if k != 'ck'} for o in old if o['url'] not in p['bad']]
        olds = {(o['url'], round(o['pr'], 1), round(o['sz'])) for o in old}
        news = {(o['url'], round(o['pr'], 1), round(o['sz'])) for o in new}
        if olds == news:
            x['offs'] = new
            continue
        for o in old:
            if (o['url'], round(o['pr'], 1), round(o['sz'])) not in news:
                m = next((n for n in new if n['url'] == o['url']), None)
                why = (f"price/size now Rs{m['pr']:g}/{m['sz']:g}" if m else
                       'no longer confirmed: ' + next((n for n in p['notes'] if n.startswith(o['p'])), 'not confirmed on a live page'))
                log.append([TODAY, x['id'], x['b'], x['nm'], 'offs', why, f"{o['p']} Rs{o['pr']:g}/{o['sz']:g}", f"Rs{m['pr']:g}/{m['sz']:g}" if m else 'removed', o['url'],
                            'BigBasket price never confirmed (bot block)' if 'bigbasket' in o['url'] else 'listing changed or failed the identity/pack checks', 'updated' if m else 'removed offer'])
        for o in new:
            if not any(o['url'] == q['url'] for q in old):
                log.append([TODAY, x['id'], x['b'], x['nm'], 'offs+', 'new confirmed source', '', f"{o['p']} Rs{o['pr']:g}/{o['sz']:g}", o['url'], 'second source found by shop search', 'added'])
        if new:
            x['offs'] = sorted(new, key=lambda o: o['per'])
            linked = {o['url'] for o in new}
            x['w'] = [w for w in x.get('w') or [] if w['url'] not in linked]
            for o in old:      # a dropped offer stays as a plain shop link
                if o['url'] not in linked and o['url'] not in {w['url'] for w in x['w']}:
                    x['w'].append({'p': o['p'], 'url': o['url'], 'k': 'link'})
            if not x['w']:
                x.pop('w')
        else:
            x.pop('offs', None)
    ch = lib.recompute(d)
    lib.save(d)
    with open(os.path.join(HERE, 'fixes_log.csv'), 'a', newline='') as f:
        csv.writer(f).writerows(log)
    print('offer changes logged:', len(log), '| derived changes:', len(ch))


if __name__ == '__main__':
    if sys.argv[1] == 'match':
        match()
    else:
        judge('--apply' in sys.argv)
