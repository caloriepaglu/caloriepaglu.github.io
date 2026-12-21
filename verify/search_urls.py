"""Find listing URLs by searching shops in real Chrome, at a human pace.

    python3 verify/search_urls.py queries.json [--sites zepto,blinkit,amazon,flipkart] [--out name]

queries.json: [{"key": "a123", "q": "Brand Product Flavour"}, ...]
Writes verify/data/search/<out>.jsonl, one line per query+site: {key, q, site, cards: [{href, text}]}.
Already-searched key+site pairs are skipped, so it can be stopped and re-run.
Matching cards to products is done afterwards (match_search.py), so it can be tuned without searching again.

Uses the photo kit's browser profile (delivery location already set for Blinkit/Zepto). Search pages
only: no login, no cart. A site that shows a block page is skipped for the rest of the run.
"""
import argparse, json, os, random, sys, time
from urllib.parse import quote_plus

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lib

PROFILE = '/Users/anshul/Documents/lean-index/tools/photos/.browser-profile'
OUTDIR = os.path.join(lib.ROOT, 'verify', 'data', 'search')
SITES = {
    'zepto': 'https://www.zepto.com/search?query={q}',
    'blinkit': 'https://blinkit.com/s/?q={q}',
    'amazon': 'https://www.amazon.in/s?k={q}',
    'flipkart': 'https://www.flipkart.com/search?q={q}',
}
JS = r"""(site) => {
  const out = [], seen = new Set();
  const push = (href, text) => { text = (text || '').replace(/\s+/g, ' ').trim(); if (!href || seen.has(href) || text.length < 6) return; seen.add(href); out.push({href, text: text.slice(0, 400)}); };
  if (site === 'blinkit') {
    for (const c of document.querySelectorAll('div[role=button][id]')) if (/^\d+$/.test(c.id)) push('https://blinkit.com/prn/p/prid/' + c.id, c.innerText);
  } else if (site === 'zepto') {
    for (const a of document.querySelectorAll('a[href*="/pn/"]')) push(a.href, a.innerText);
  } else if (site === 'amazon') {
    for (const c of document.querySelectorAll('div[data-component-type="s-search-result"]')) {
      if (/Sponsored/.test(c.innerText.slice(0, 200))) continue;
      const a = c.querySelector('a[href*="/dp/"]'); if (a) push(a.href.split('/ref=')[0], c.innerText);
    }
  } else if (site === 'flipkart') {
    for (const a of document.querySelectorAll('a[href*="/p/itm"]')) push(a.href, (a.closest('div[data-id]') || a).innerText);
  }
  return out;
}"""
BLOCK = ('Access Denied', 'are you a robot', 'captcha', 'unusual traffic', 'Request blocked',
         'HTTP ERROR 429', 'Too Many Requests', 'This page isn’t working', "This page isn't working")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('queries'); ap.add_argument('--sites', default='zepto,blinkit,amazon,flipkart'); ap.add_argument('--out', default='hits'); ap.add_argument('--profile', default=PROFILE)
    ap.add_argument('--gap', type=float, default=1.5, help='minimum seconds between searches (random up to 2x)')
    ap.add_argument('--scroll', type=int, default=1, help='scroll steps per results page (brand searches need more)')
    ap.add_argument('--max-cards', type=int, default=24)
    a = ap.parse_args()
    qs = json.load(open(a.queries))
    os.makedirs(OUTDIR, exist_ok=True)
    path = os.path.join(OUTDIR, a.out + '.jsonl')
    done = set()
    if os.path.exists(path):
        for l in open(path):
            r = json.loads(l); done.add((r['key'], r['site']))
    sites = a.sites.split(',')
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    ctx = pw.chromium.launch_persistent_context(a.profile, channel='chrome', headless=False, viewport={'width': 1366, 'height': 900}, locale='en-IN')
    pg = ctx.new_page()
    blocked, strikes = set(), {}
    try:
        for i, q in enumerate(qs, 1):
            for s in sites:
                if s in blocked or (q['key'], s) in done:
                    continue
                try:
                    pg.goto(SITES[s].format(q=quote_plus(q['q'])), wait_until='domcontentloaded', timeout=45000)
                    for _ in range(10):  # wait until result cards render (max ~5 s)
                        pg.wait_for_timeout(500)
                        if pg.evaluate(JS, s):
                            break
                    pg.mouse.wheel(0, 1800); pg.wait_for_timeout(500)
                    head = pg.evaluate("() => document.body ? document.body.innerText.slice(0, 600) : ''")
                    if any(b.lower() in head.lower() for b in BLOCK):
                        # a rate-limit or block page is not "no results": wait once, then give up on this site
                        if strikes.get(s):
                            print(f'  {s}: block page again, stopping this site for the rest of the run', flush=True); blocked.add(s); continue
                        strikes[s] = 1
                        print(f'  {s}: block page, waiting 3 min before one retry', flush=True); time.sleep(180)
                        pg.goto(SITES[s].format(q=quote_plus(q['q'])), wait_until='domcontentloaded', timeout=45000); pg.wait_for_timeout(4000)
                        head = pg.evaluate("() => document.body ? document.body.innerText.slice(0, 600) : ''")
                        if any(b.lower() in head.lower() for b in BLOCK):
                            print(f'  {s}: still blocked, stopping this site', flush=True); blocked.add(s); continue
                    strikes[s] = 0
                    cards, seenh = [], set()
                    for _ in range(a.scroll):  # lists load more as you scroll and may drop earlier cards: merge
                        for c in pg.evaluate(JS, s):
                            if c['href'] not in seenh:
                                seenh.add(c['href']); cards.append(c)
                        if a.scroll == 1:
                            break
                        pg.mouse.wheel(0, 2200); pg.wait_for_timeout(900)
                except Exception as e:
                    print(f'  {s} "{q["q"]}": {type(e).__name__}'); cards = None
                if cards is not None:
                    with open(path, 'a') as fh:
                        fh.write(json.dumps({'key': q['key'], 'q': q['q'], 'site': s, 'cards': cards[:a.max_cards]}, ensure_ascii=False) + '\n')
                time.sleep(random.uniform(a.gap, 2 * a.gap))
            if i % 10 == 0:
                print(f'{i}/{len(qs)} queries done', flush=True)
    finally:
        ctx.close(); pw.stop()


if __name__ == '__main__':
    main()
