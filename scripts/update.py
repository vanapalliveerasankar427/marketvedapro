"""MarketVedaPro live data job.

Writes data/live.json with real market data only. Nothing here is estimated or invented:
a figure that a source does not publish is left out, and the site shows "–" for it.

Sources
  idx, cues, sectors  Yahoo Finance chart API
  stocks              NSE "stocks traded" list (every traded NSE stock)
  fno                 NSE "securities in F&O" index + NSE lot-size file + NSE OI spurts
  results dates       NSE event calendar
  ipos                NSE current, upcoming and past issues
  gold / silver       dP Gold live rate broadcast
  tw (tomorrow watch) built from today's real closing moves after 3:30 PM IST,
                      with a track record checked against the next session's close

Runs on a schedule during Indian market hours only (see .github/workflows/data.yml).
It never loops or restarts itself.
"""
import csv, io, json, os, time, datetime as dt, urllib.request, urllib.parse, http.cookiejar

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
OUT = os.path.join(ROOT, 'data', 'live.json')
TRACK = os.path.join(ROOT, 'data', 'track.json')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime.now(IST)

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def get(url, ref=None, tries=3):
    last = None
    for i in range(tries):
        try:
            h = {'User-Agent': UA, 'Accept': 'application/json,text/plain,*/*', 'Accept-Language': 'en-US,en;q=0.9'}
            if ref:
                h['Referer'] = ref
            with op.open(urllib.request.Request(url, headers=h), timeout=25) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            last = e
            time.sleep(2 + i * 3)
    print('FAILED', url[:110], last)
    return None


def getj(url, ref=None):
    t = get(url, ref)
    try:
        return json.loads(t) if t else None
    except Exception:
        return None


def fnum(v):
    try:
        if v in (None, '', '-'):
            return None
        return float(str(v).replace(',', ''))
    except Exception:
        return None


# ---------------- Yahoo: indices, global cues, sectors ----------------
def yq(sym, spark=False):
    rng = '&range=1d&interval=5m' if spark else '&range=5d&interval=1d'
    j = getj(f'https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?includePrePost=false{rng}')
    try:
        res = j['chart']['result'][0]
        m = res['meta']
        c = m['regularMarketPrice']
        pc = m.get('chartPreviousClose') if not spark else (m.get('previousClose') or m.get('chartPreviousClose'))
        if spark and not pc:
            pc = m.get('chartPreviousClose')
        out = {'c': round(c, 2), 'p': round((c - pc) / pc * 100, 2)}
        if spark:
            closes = [round(x, 2) for x in (res.get('indicators', {}).get('quote', [{}])[0].get('close') or []) if x]
            if len(closes) >= 2:
                out['h'] = closes[-60:]
        return out
    except Exception:
        return None


IDX = {'NIFTY': '^NSEI', 'SENSEX': '^BSESN', 'BANKNIFTY': '^NSEBANK', 'MIDCAP': 'NIFTY_MIDCAP_100.NS',
       'SMALLCAP': '^CNXSC', 'VIX': '^INDIAVIX', 'NIFTYIT': '^CNXIT'}
CUES = [('US tech (Nasdaq)', '^IXIC'), ('Dow Jones', '^DJI'), ('S&P 500', '^GSPC'), ('Brent crude', 'BZ=F'),
        ('Nikkei 225', '^N225'), ('Hang Seng', '^HSI')]
SECT = [('IT', '^CNXIT'), ('Bank', '^NSEBANK'), ('Pharma', '^CNXPHARMA'), ('FMCG', '^CNXFMCG'),
        ('Auto', '^CNXAUTO'), ('Metal', '^CNXMETAL'), ('Energy', '^CNXENERGY'), ('Realty', '^CNXREALTY')]


def indices():
    out = {}
    for k, s in IDX.items():
        q = yq(s, spark=k in ('NIFTY', 'SENSEX'))
        if q:
            out[k] = q
    return out


def pct_list(pairs):
    out = []
    for name, sym in pairs:
        q = yq(sym)
        if q:
            out.append([name, q['p']])
    return out


# ---------------- NSE ----------------
NSE = 'https://www.nseindia.com'


def nse_session():
    get(NSE + '/', None)
    get(NSE + '/market-data/live-equity-market', NSE + '/')


def size(mcap_cr):
    if mcap_cr is None:
        return None
    return 'L' if mcap_cr >= 20000 else 'M' if mcap_cr >= 5000 else 'S'


def equity_names():
    """Company names from NSE's published equity list (public archive file)."""
    t = get('https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv', NSE + '/')
    out = {}
    for row in csv.DictReader(io.StringIO(t or '')):
        row = {k.strip(): (v or '').strip() for k, v in row.items() if k}
        if row.get('SYMBOL') and row.get('NAME OF COMPANY'):
            out[row['SYMBOL']] = row['NAME OF COMPANY']
    return out


def nse_stocks():
    ref = NSE + '/market-data/stocks-traded'
    j = getj(NSE + '/api/live-analysis-stocksTraded', ref)
    rows = (j or {}).get('total', {}).get('data') or []
    if rows:
        print('stocksTraded sample row:', {k: rows[0].get(k) for k in ('symbol', 'lastPrice', 'totalMarketCap', 'issuedCap')})
    names = equity_names()
    print('equity names:', len(names))
    out = {}
    for r in rows:
        if r.get('series') not in ('EQ', 'BE', 'BZ', 'SM', 'ST'):
            continue
        try:
            c = float(r['lastPrice'])
            mc = fnum(r.get('totalMarketCap'))  # NSE gives this in ₹ lakh
            if mc:
                mc = round(mc / 100, 0)
            else:
                sh = fnum(r.get('issuedCap'))  # shares issued
                mc = round(sh * c / 1e7, 0) if sh else None  # ₹ crore
            sym = r['symbol']
            out[sym] = {'s': sym, 'n': names.get(sym) or sym, 'c': c, 'p': round(float(r['pchange']), 2),
                        'mc': mc, 'z': size(mc)}
        except Exception:
            pass
    return list(out.values())


def nse_date(s):
    for f in ('%d-%b-%Y', '%d-%B-%Y', '%d %b %Y', '%Y-%m-%d'):
        try:
            return dt.datetime.strptime(str(s).strip()[:11], f).date()
        except Exception:
            pass
    return None


def short(d):
    return d.strftime('%-d %b') if d else None


def results_due():
    """symbol -> date of an upcoming board meeting on financial results (next 10 days)."""
    j = getj(NSE + '/api/event-calendar', NSE + '/companies-listing/corporate-filings-event-calendar')
    out, today = {}, NOW.date()
    for r in j or []:
        if 'result' not in str(r.get('purpose', '')).lower():
            continue
        d = nse_date(r.get('date'))
        if d and today <= d <= today + dt.timedelta(days=10):
            s = r.get('symbol')
            if s and (s not in out or d < out[s]):
                out[s] = d
    return out


def lot_sizes():
    t = get('https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv', NSE + '/')
    out = {}
    if not t:
        return out
    for row in csv.reader(io.StringIO(t)):
        if len(row) < 3 or row[1].strip().upper() == 'SYMBOL':
            continue
        sym = row[1].strip()
        for v in row[2:]:
            n = fnum(v.strip())
            if n:
                out[sym] = int(n)
                break
    return out


def oi_change():
    j = getj(NSE + '/api/live-analysis-oi-spurts-underlyings', NSE + '/market-data/oi-spurts')
    out = {}
    for r in (j or {}).get('data', []):
        prev, chg = fnum(r.get('prevOI')), fnum(r.get('changeInOI'))
        if r.get('symbol') and prev and chg is not None:
            out[r['symbol']] = round(chg / prev * 100, 2)
    return out


def fno_list(res, stocks):
    lots, oi = lot_sizes(), oi_change()
    print('F&O lot sizes:', len(lots), 'OI rows:', len(oi))
    px = {s['s']: s for s in stocks}
    out = []
    for sym, lot in lots.items():
        s = px.get(sym)
        if not s:
            continue  # indices (NIFTY, BANKNIFTY...) and symbols not traded today
        it = {'s': sym, 'n': s['n'], 'c': s['c'], 'p': s['p'], 'lot': lot, 'fp': s['c'],
              'oi': oi.get(sym), 'res': short(res.get(sym))}
        tags = []
        if it['oi'] is not None and abs(it['oi']) >= 5:
            tags.append(f"OI {'+' if it['oi'] >= 0 else '−'}{abs(it['oi']):.1f}%")
        if it['res']:
            tags.append(f"Results {it['res']}")
        if tags:
            it['tags'] = tags
        out.append(it)
    return out


# ---------------- IPOs ----------------
def price_band(r):
    for k in ('issuePrice', 'priceBand', 'issuePriceRange'):
        v = r.get(k)
        if v:
            nums = [x for x in str(v).replace('Rs.', ' ').replace('Rs', ' ').replace('to', ' ').replace('-', ' ').split()
                    if x.replace('.', '', 1).isdigit()]
            if len(nums) >= 2:
                return f'₹{nums[0]}–{nums[-1]}'
            if nums:
                return f'₹{nums[0]}'
    return None


def add_workdays(d, n):
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def ipo_item(r, kind):
    start, end = nse_date(r.get('issueStartDate')), nse_date(r.get('issueEndDate'))
    name = r.get('companyName') or r.get('symbol')
    if not name or not start or not end:
        return None
    sme = str(r.get('series', '')).upper() in ('SME', 'ST', 'SM') or 'sme' in str(r.get('isBse', '')).lower()
    today = NOW.date()
    # SEBI T+3 timetable: allotment on T+1 and listing on T+3 working days after the issue closes.
    allot, listing = add_workdays(end, 1), add_workdays(end, 3)
    lst = nse_date(r.get('listingDate')) or listing
    if today < start:
        st = 'upcoming'
    elif today <= end:
        st = 'open'
    elif today < allot:
        st = 'closed'
    elif today < lst:
        st = 'allot'
    else:
        st = 'listed'
    it = {'id': str(r.get('symbol') or name).lower().replace(' ', '-')[:30], 'n': name, 't': 'SME' if sme else 'MAIN',
          'pr': price_band(r), 'open': short(start), 'close': short(end), 'allot': short(allot), 'list': short(lst),
          'st': st, 'gmp': None, 'reg': None}
    lot = fnum(r.get('minBidQuantity') or r.get('lotSize') or r.get('marketLot'))
    if lot:
        it['lot'] = int(lot)
    sub = fnum(r.get('noOfTime') or r.get('noOfTimesSubscribed') or r.get('subscription'))
    if sub is not None:
        it['sub'] = round(sub, 2)
    lp = fnum(r.get('listingPrice'))
    if lp:
        it['lp'] = lp
    return it


def ipos():
    ref = NSE + '/market-data/all-upcoming-issues-ipo'
    rows = []
    for url, kind in ((NSE + '/api/ipo-current-issue', 'cur'),
                      (NSE + '/api/all-upcoming-issues?category=ipo', 'up'),
                      (NSE + '/api/public-past-issues', 'past')):
        j = getj(url, ref)
        data = j if isinstance(j, list) else (j or {}).get('data', [])
        for r in data or []:
            if kind == 'past':
                end = nse_date(r.get('issueEndDate') or r.get('ipoEndDate'))
                if not end or (NOW.date() - end).days > 10:
                    continue
                r.setdefault('issueStartDate', r.get('ipoStartDate'))
                r.setdefault('issueEndDate', r.get('ipoEndDate'))
                r.setdefault('companyName', r.get('company'))
            rows.append((r, kind))
    out, seen = [], set()
    for r, kind in rows:
        it = ipo_item(r, kind)
        if it and it['n'] not in seen:
            seen.add(it['n'])
            out.append(it)
    return out


# ---------------- Gold / silver ----------------
DP = 'https://statewisebcast.dpgold.in:7768/VOTSBroadcastStreaming/Services/xml/GetLiveRateByTemplateID/dpgold'


def dp_rates():
    t = get(DP)
    if not t:
        return None
    g = {}
    for line in t.splitlines():
        p = [x.strip() for x in line.split('\t')]
        if len(p) < 5:
            continue
        name = p[2].upper()
        val = fnum(p[4]) or fnum(p[3])  # selling rate, else buying rate
        if not val:
            continue
        if 'GOLD' in name and '999' in name and 'g24' not in g:
            g['g24'] = round(val * 10 if val < 50000 else val, 0)  # per 10 g
        if 'GOLD' in name and ('916' in name or '22K' in name or '22 K' in name) and 'g22' not in g:
            g['g22'] = round(val * 10 if val < 50000 else val, 0)
        if 'SILVER' in name and '1 KG' in name and 's' not in g:
            g['s'] = round(val, 0)  # per kg
    print('gold parsed:', g)
    if 'g24' not in g:
        return None
    g['src'] = 'dP Gold'
    return g


# ---------------- Tomorrow's watch + track record ----------------
def tomorrow_watch(stocks, res, old_tw):
    """After the close: today's biggest real moves among companies worth ₹1,000 Cr or more."""
    after_close = NOW.weekday() < 5 and (NOW.hour, NOW.minute) >= (15, 30)
    if not after_close or len(stocks) < 200:
        return old_tw
    big = [s for s in stocks if (s.get('mc') or 0) >= 1000]

    def item(s):
        r = res.get(s['s'])
        why = f"{'Up' if s['p'] >= 0 else 'Down'} {abs(s['p']):.2f}% at today's close"
        if r:
            why += f"; results on {short(r)}"
        it = {'s': s['s'], 'n': s['n'], 'c': s['c'], 'p': s['p'], 'why': why,
              'tag': 'Results due' if r else ('Big rise' if s['p'] >= 0 else 'Big fall')}
        if s.get('sec'):
            it['sec'] = s['sec']
        return it

    up = [item(s) for s in sorted([s for s in big if s['p'] >= 4], key=lambda x: -x['p'])[:15]]
    dn = [item(s) for s in sorted([s for s in big if s['p'] <= -4], key=lambda x: x['p'])[:15]]
    return {'t': NOW.astimezone(dt.timezone.utc).isoformat(timespec='seconds'), 'd': NOW.date().isoformat(),
            'up': up, 'dn': dn}


def track_record(stocks, tw):
    """Score the previous session's list against today's close, once per trading day."""
    try:
        tr = json.load(open(TRACK))
    except Exception:
        tr = {'hit': 0, 'tot': 0, 'scored': [], 'pending': None}
    after_close = NOW.weekday() < 5 and (NOW.hour, NOW.minute) >= (15, 30)
    today = NOW.date().isoformat()
    pend = tr.get('pending')
    if after_close and pend and pend.get('d') != today and pend['d'] not in tr['scored'] and len(stocks) > 200:
        px = {s['s']: s['p'] for s in stocks}
        for sym in pend.get('up', []):
            if sym in px:
                tr['tot'] += 1
                tr['hit'] += px[sym] > 0
        for sym in pend.get('dn', []):
            if sym in px:
                tr['tot'] += 1
                tr['hit'] += px[sym] < 0
        tr['scored'] = (tr['scored'] + [pend['d']])[-30:]
    if tw and tw.get('d') == today:
        tr['pending'] = {'d': today, 'up': [x['s'] for x in tw['up']], 'dn': [x['s'] for x in tw['dn']]}
    json.dump(tr, open(TRACK, 'w'), separators=(',', ':'))
    return {'hit': int(tr['hit']), 'tot': int(tr['tot'])}


def main():
    old = {}
    try:
        old = json.load(open(OUT))
    except Exception:
        pass
    if old.get('sample'):
        old = {}  # never carry demo figures forward
    data = {'t': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}
    data['idx'] = indices() or old.get('idx', {})
    data['cues'] = pct_list(CUES) or old.get('cues', [])
    data['sectors'] = pct_list(SECT) or old.get('sectors', [])
    st = nse_stocks()
    data['stocks'] = st if len(st) > 200 else old.get('stocks', [])
    res = results_due()
    data['fno'] = fno_list(res, data['stocks']) or old.get('fno', [])
    data['ipos'] = ipos() or old.get('ipos', [])
    data['gold'] = dp_rates() or old.get('gold')
    tw = tomorrow_watch(data['stocks'], res, old.get('tw'))
    if tw:
        tw['rec'] = track_record(data['stocks'], tw)
        data['tw'] = tw
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(data, open(OUT, 'w'), separators=(',', ':'), ensure_ascii=False)
    print('idx', list(data['idx']), 'cues', len(data['cues']), 'sectors', len(data['sectors']),
          'stocks', len(data['stocks']), 'fno', len(data['fno']), 'ipos', len(data['ipos']),
          'gold', bool(data['gold']), 'tw', bool(data.get('tw')))


if __name__ == '__main__':
    main()
