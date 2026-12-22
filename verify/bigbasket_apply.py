"""Apply BigBasket prices read in the owner's own Chrome (Claude in Chrome, human pace).

    python3 verify/bigbasket_apply.py          # dry run
    python3 verify/bigbasket_apply.py --apply

Input: verify/data/links/bigbasket_live.txt, one line per page read:
    pd_id|price|mrp|pack (w)|avail_status|schema availability|page heading
An offer is marked checked (ck) only when: in stock, price <= MRP, the heading names every flavour word we
name, the pack on the page equals our stored pack (heading '(N pcs x W g)' / '(Pack of N)' multiplied out),
and the price per 100 is within 0.5-2x of the price we had (else it is listed for a look, not applied).
"""
import csv, json, os, re, sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib
from reconcile import flavour_conflict

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = date.today().isoformat()
QTY = re.compile(r'([\d.]+)\s*(g|gm|kg|ml|l|ltr)\b', re.I)


def pack(w, h1):
    m = QTY.search(w or '')
    if not m:
        return None
    q = float(m.group(1)) * (1000 if m.group(2).lower() in ('kg', 'l', 'ltr') else 1)
    pcs = re.search(r'\((\d+)\s*pcs?\s*x\s*([\d.]+)\s*(g|ml)', h1 or '', re.I)
    if pcs and abs(int(pcs.group(1)) * float(pcs.group(2)) - q) < 2:
        return q                       # "270 g (6 pcs x 45 g)": w is already the total
    pk = re.search(r'\(pack of (\d+)\)', h1 or '', re.I)
    if pk:
        return q * int(pk.group(1))    # "70 g (Pack of 6)": w is one piece
    return q


def main(apply=False):
    d = lib.load()
    P = {x['id']: x for x in d}
    todo = {re.search(r'/pd/(\d+)', r['url']).group(1): r for r in json.load(open(os.path.join(HERE, 'data', 'links', 'bigbasket_todo.json'))) if '/pd/' in r['url']}
    ok, look, log = [], [], []
    for line in open(os.path.join(HERE, 'data', 'links', 'bigbasket_live.txt')):
        pid, price, mrp, w, av, lda, h1 = (line.rstrip('\n').split('|') + [''] * 7)[:7]
        r = todo.get(pid)
        if not r or not price:
            continue
        x = P[r['id']]
        price, mrp = float(price), float(mrp) if mrp else None
        sz = pack(w, h1)
        _, miss = flavour_conflict(f"{x['nm']} {x.get('v') or ''}", h1)
        o = next(o for o in x['offs'] if o['url'] == r['url'])
        why = []
        if av != '001' or lda != 'InStock':
            why.append('not in stock')
        if mrp and price > mrp:
            why.append('price > MRP')
        if miss:
            why.append(f'flavour {miss} not in heading')
        if not sz or abs(sz - o['sz']) / o['sz'] > 0.03:
            why.append(f'pack {sz} vs ours {o["sz"]:g}')
        per = price / sz * 100 if sz else None
        if per and not (0.5 <= per / o['per'] <= 2):
            why.append(f'per 100 {per:.0f} vs ours {o["per"]:.0f}')
        if why:
            look.append((x['id'], h1[:60], '; '.join(why)))
            continue
        ok.append((x['id'], o['pr'], price, h1[:60]))
        if apply:
            old = (o['pr'], o.get('mrp'))
            o.update(pr=round(price, 2), sz=sz, per=round(per, 2), ck=TODAY)
            if mrp:
                o['mrp'] = round(mrp, 2)
            if old != (o['pr'], o.get('mrp')):
                log.append([TODAY, x['id'], x['b'], x['nm'], 'offs', 'BigBasket price re-read in owner\'s browser',
                            f'Rs{old[0]:g} mrp {old[1]}', f'Rs{price:g} mrp {mrp}', r['url'], 'price changed since last capture', 'updated'])
    for i, old, new, h in ok:
        print('OK  ', i, f'{old:g} -> {new:g}', h)
    for i, h, why in look:
        print('LOOK', i, h, '|', why)
    print(f'checked: {len(ok)} | need a look: {len(look)}')
    if apply:
        x2 = [x for x in d if x.get('offs')]
        for x in x2:
            x['offs'].sort(key=lambda o: o['per'])
        lib.recompute(d)
        lib.save(d)
        with open(os.path.join(HERE, 'fixes_log.csv'), 'a', newline='') as f:
            csv.writer(f).writerows(log)


if __name__ == '__main__':
    main('--apply' in sys.argv)
