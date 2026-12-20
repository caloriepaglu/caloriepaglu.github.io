"""Find nutrition labels for products the site can't score yet (ok:false), so their values can be filled in.

    python3 verify/fill_missing.py collect   # candidate images per unscored product (BigBasket CDN, listing galleries, notes)
    python3 verify/fill_missing.py ocr       # download + OCR the new images (cached, shared with labels.py)
    python3 verify/fill_missing.py batches   # rank label-like images and write agent review batches
    python3 verify/fill_missing.py apply     # apply agent readings that pass the checks; the rest go to recheck

labels.py checks products that already have values; this script is for the ones that have none.
Agent readings are saved in verify/data/fill/result*.json. A reading is applied only when:
  * the agent says the image is this exact product and flavour (same_product true, confidence high),
  * protein, energy, carbs and fat are all present, per 100 g/ml,
  * energy agrees with 4*protein + 4*carbs + 9*fat within 12% (fibre at 2 kcal/g also tried),
  * sugar <= carbs, saturated fat <= fat, and protein + carbs + fat <= 100 g.
"""
import glob, json, os, re, sys
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
import labels

DATA = labels.DATA
FILL = os.path.join(DATA, 'fill')
CANDS = os.path.join(FILL, 'candidates.json')
IMG_RE = re.compile(r'https?://\S+?\.(?:jpe?g|png|webp)(?:\?\S*)?', re.I)


def collect():
    os.makedirs(FILL, exist_ok=True)
    d = lib.load()
    L = labels.latest_listings()
    bbg = json.load(open(labels.CANDS)).get('_bb', {})
    out = {}
    for x in d:
        if x.get('ok'):
            continue
        c = []
        for t in x.get('notes') or []:
            c += [dict(url=u.rstrip('.,;)'), src='note', listing=None) for u in IMG_RE.findall(t)]
        for o in (x.get('offs') or []) + (x.get('w') or []):
            u = o.get('url') or ''
            m = re.search(r'bigbasket\.com/pd/(\d+)', u)
            if m:
                c += [dict(url=v, src='bigbasket-cdn', listing=u) for v in bbg.get(m.group(1), [])]
            r = L.get(u)
            if r and r.get('images'):
                c += [dict(url=v, src=r['platform'], listing=u) for v in r['images'] if v and v.startswith('http')]
        seen, cc = set(), []
        for e in c:
            if e['url'] not in seen:
                seen.add(e['url']); cc.append(e)
        out[x['id']] = cc
    json.dump(out, open(CANDS, 'w'), indent=0)
    print('unscored products:', len(out), 'with images:', sum(1 for v in out.values() if v), 'images:', sum(len(v) for v in out.values()))


def ocr():
    os.makedirs(labels.IMG, exist_ok=True); os.makedirs(labels.OCR, exist_ok=True)
    cands = json.load(open(CANDS))
    urls = sorted({e['url'] for v in cands.values() for e in v})
    todo = [u for u in urls if not os.path.exists(os.path.join(labels.OCR, labels.h(u) + '.json'))]
    print('images to OCR:', len(todo), 'of', len(urls), flush=True)
    with ThreadPoolExecutor(8) as dl, ProcessPoolExecutor(5) as px:
        paths = list(dl.map(labels._download, todo))
        ok = [(u, p) for u, p in paths if p]
        print('downloaded', len(ok), flush=True)
        for i, ((u, p), res) in enumerate(zip(ok, px.map(labels._ocr_one, [p for _, p in ok], chunksize=4))):
            json.dump({'url': u, 'lines': res}, open(os.path.join(labels.OCR, labels.h(u) + '.json'), 'w'))
            if i % 100 == 0:
                print('ocr', i, flush=True)
        for u, p in paths:
            if not p:
                json.dump({'url': u, 'lines': [], 'error': 'download failed'}, open(os.path.join(labels.OCR, labels.h(u) + '.json'), 'w'))


def label_score(lab):
    f = lab['fields']
    return len(f) + 2 * ('kcal' in f) + 2 * ('pro' in f) + ('carb' in f) + ('fat' in f) + (3 if re.search(r'per\s*100', lab['text'], re.I) else 0)


def batches(n_per=14):
    d = {x['id']: x for x in lib.load()}
    cands = json.load(open(CANDS))
    L = labels.latest_listings()
    items, noimg = [], []
    for pid, cc in cands.items():
        x = d[pid]
        ranked = []
        for e in cc:
            p = os.path.join(labels.OCR, labels.h(e['url']) + '.json')
            if not os.path.exists(p):
                continue
            o = json.load(open(p))
            if not isinstance(o.get('lines'), list) or not o['lines']:
                continue
            lab = labels.parse_label(o['lines'])
            s = label_score(lab) + (6 if lab['is_label'] else 0)
            ranked.append((s, e, lab))
        ranked.sort(key=lambda t: -t[0])
        top = [t for t in ranked if t[0] >= 4][:3]
        texts = []
        for o in (x.get('offs') or []) + (x.get('w') or []):
            r = L.get(o.get('url'))
            if r and r.get('nutrition_page_text'):
                texts.append({'listing': o['url'], 'text': r['nutrition_page_text'][:1200]})
        item = {'id': pid, 'brand': x['b'], 'name': x['nm'], 'variant': x.get('v'), 'unit': x['u'], 'serving_now': x.get('sv'),
                'category': x['c'], 'values_now_per100': {k: v for k, v in (x.get('n') or {}).items() if v is not None},
                'why_unscored': [*(x.get('iss') or []), *([x['fl']] if x.get('fl') else []), *(x.get('notes') or [])][:3],
                'label_images': [{'file': os.path.relpath(os.path.join(labels.IMG, labels.h(e['url']) + '.png'), lib.ROOT),
                                  'url': e['url'], 'from': e['src'], 'listing': e['listing'], 'ocr_text': lab['text'][:900]} for s, e, lab in top],
                'page_texts': texts[:2],
                'links': [o.get('url') for o in (x.get('offs') or []) + (x.get('w') or []) if o.get('url')][:5]}
        (items if (top or texts) else noimg).append(item)
    os.makedirs(FILL, exist_ok=True)
    for f in glob.glob(os.path.join(FILL, 'batch*.json')):
        os.remove(f)
    for i in range(0, len(items), n_per):
        json.dump(items[i:i + n_per], open(os.path.join(FILL, f'batch{i // n_per:02d}.json'), 'w'), indent=1)
    for i in range(0, len(noimg), n_per):
        json.dump(noimg[i:i + n_per], open(os.path.join(FILL, f'batch_web{i // n_per:02d}.json'), 'w'), indent=1)
    print('with label-like image or page text:', len(items), '| need web search:', len(noimg))


CORE = ('pro', 'kcal', 'carb', 'fat')


def check(v):
    """v: per-100 values. Returns a list of problems (empty = passes)."""
    p = []
    if any(v.get(k) is None for k in CORE):
        return ['missing ' + ','.join(k for k in CORE if v.get(k) is None)]
    pro, kcal, carb, fat = (float(v[k]) for k in CORE)
    fib = float(v.get('fib') or 0)
    calc = [4 * pro + 4 * carb + 9 * fat, 4 * pro + 4 * (carb - fib) + 9 * fat + 2 * fib]
    if not any(abs(kcal - c) <= max(15, 0.12 * kcal) for c in calc):
        p.append(f'energy {kcal} vs computed {round(calc[0])}')
    if pro + carb + fat > 101:
        p.append('protein+carbs+fat over 100 g')
    if v.get('sug') is not None and float(v['sug']) > carb + 0.5:
        p.append('sugar > carbs')
    if v.get('asug') is not None and v.get('sug') is not None and float(v['asug']) > float(v['sug']) + 0.5:
        p.append('added sugar > sugar')
    if v.get('sfat') is not None and float(v['sfat']) > fat + 0.3:
        p.append('sat fat > fat')
    return p


def apply(dry=False):
    import csv, datetime
    d = lib.load()
    by = {x['id']: x for x in d}
    res = {}
    for f in sorted(glob.glob(os.path.join(FILL, 'result*.json'))):
        for r in json.load(open(f)):
            res[r['id']] = r
    today = datetime.date.today().isoformat()
    acc_path = os.path.join(FILL, 'accepted.json')
    ACC = json.load(open(acc_path)) if os.path.exists(acc_path) else {}  # owner-approved exceptions, with reason
    applied, held = [], []
    for pid, r in res.items():
        x = by.get(pid)
        if not x or x.get('ok'):
            continue
        v = {k: (r.get('per100') or {}).get(k) for k in ('pro', 'kcal', 'carb', 'sug', 'asug', 'fat', 'sfat', 'fib')}
        probs = check(v)
        a = ACC.get(pid)
        if a and a.get('iss'):  # clear label whose printed kcal doesn't add up: publish as printed, flagged
            probs = [q for q in probs if not q.startswith('energy')]
        if not r.get('same_product'):
            probs.append('image may be another product or flavour')
        if r.get('confidence') != 'high' and not (a and r.get('confidence') == 'medium'):
            probs.append('agent confidence ' + str(r.get('confidence')))
        if probs or r.get('status') != 'found':
            held.append((pid, x, r, probs or [r.get('status')]))
            continue
        old = dict(x.get('n') or {})
        x['n'] = {k: (round(float(v[k]), 2) if v[k] is not None else None) for k in v}
        if a and a.get('sv'):
            x['sv'] = float(a['sv']); x.pop('svt', None)
        elif r.get('serving_g'):
            x['sv'] = float(r['serving_g']); x.pop('svt', None)
        if a and a.get('v'):
            x['v'] = a['v']
        x['ok'] = True
        x['ns'] = r.get('source_label') or 'pack label'
        x['dt'] = today
        for k in ('iss', 'fl'):
            x.pop(k, None)
        if a and a.get('iss'):
            x['iss'] = ["Printed calories don't match protein, carbs and fat"]
        x['notes'] = (x.get('notes') or []) + [f"Nutrition filled {today} from {r.get('source_label') or 'label'}: {r.get('source_url') or ''}" + (f" (accepted: {a['why']})" if a else '')]
        applied.append((pid, x, r, old))
    print('applied', len(applied), 'held', len(held))
    if dry:
        for pid, x, r, probs in held:
            print('  HOLD', pid, x['b'], x['nm'][:40], probs)
        return
    lib.recompute(d)
    lib.save(d)
    log = os.path.join(lib.ROOT, 'verify', 'fixes_log.csv')
    new = not os.path.exists(log)
    with open(log, 'a', newline='') as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(['date', 'id', 'brand', 'name', 'field', 'old', 'new', 'source', 'why'])
        for pid, x, r, old in applied:
            for k, nv in x['n'].items():
                if nv is not None and old.get(k) != nv:
                    w.writerow([today, pid, x['b'], x['nm'], 'n.' + k, old.get(k), nv, r.get('source_url'), 'filled from label: product had no score'])
    rc = os.path.join(lib.ROOT, 'verify', 'recheck.csv')
    rows = list(csv.reader(open(rc))) if os.path.exists(rc) else []
    hdr = rows[0] if rows else ['id', 'what', 'reason', 'url']
    done = {a[0] for a in applied} | {h[0] for h in held}
    keep = [row for row in rows[1:] if not (row and row[0] in done and row[1] == 'nutrition_missing')]
    for pid, x, r, probs in held:
        keep.append([pid, 'nutrition_missing', 'label reading not trusted yet: ' + '; '.join(map(str, probs)) + (' | ' + r['note'] if r.get('note') else ''), r.get('source_url') or ''])
    with open(rc, 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(hdr); w.writerows(keep)


if __name__ == '__main__':
    a = sys.argv[1]
    if a == 'apply':
        apply(dry='--dry' in sys.argv)
    else:
        {'collect': collect, 'ocr': ocr, 'batches': batches}[a]()
