"""MarketVedaPro fundamentals job (value-stock checklist).

Writes data/fund.json once a day after market close (e.g. 18:30 IST, Mon-Fri).
For every NSE stock in data/live.json with market cap >= MIN_MCAP_CR it stores the
eight checklist figures, taken from Yahoo Finance (SYMBOL.NS):

  pe    trailing P/E                      summaryDetail.trailingPE
  pb    price / book                      defaultKeyStatistics.priceToBook
  peg   PEG ratio                         defaultKeyStatistics.pegRatio (often missing for Indian stocks)
  pfcf  price / free cash flow            marketCap / financialData.freeCashflow (only when FCF > 0)
  roe   return on equity, %               financialData.returnOnEquity
  gm    gross margin, %                   financialData.grossMargins
  roce  return on capital employed, %     EBIT / (total assets - current liabilities), latest annual
  roic  return on invested capital, %     EBIT x (1 - tax rate) / invested capital, latest annual

A figure Yahoo does not publish is left out (null); the site shows it as "–" and counts it as not met.
Nothing is estimated or filled in.

Run:  python3 scripts/fundamentals.py
"""
import json, os, time, datetime as dt, urllib.request, urllib.parse, http.cookiejar

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
LIVE = os.path.join(ROOT, 'data', 'live.json')
OUT = os.path.join(ROOT, 'data', 'fund.json')
MIN_MCAP_CR = 500          # skip tiny illiquid companies
TIME_BUDGET = 40 * 60    # stop and save after 40 minutes
PAUSE = 0.35               # seconds between requests, to stay polite
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'

cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json,*/*'})
            with op.open(req, timeout=25) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            print('retry', url[:90], e)
            time.sleep(2 + i * 3)
    return None


def getj(url):
    t = get(url)
    try:
        return json.loads(t) if t else None
    except Exception:
        return None


def crumb():
    get('https://fc.yahoo.com/')  # sets the consent cookie
    c = get('https://query2.finance.yahoo.com/v1/test/getcrumb')
    return c.strip() if c and len(c) < 40 else None


def raw(d, *path):
    for k in path:
        d = (d or {}).get(k)
    if isinstance(d, dict):
        d = d.get('raw')
    return d if isinstance(d, (int, float)) else None


def summary(sym, cr):
    mods = 'summaryDetail,defaultKeyStatistics,financialData,price'
    j = getj(f'https://query2.finance.yahoo.com/v10/finance/quoteSummary/{sym}?modules={mods}&crumb={urllib.parse.quote(cr or "")}')
    try:
        return j['quoteSummary']['result'][0]
    except Exception:
        return None


def annual(sym):
    types = 'annualEBIT,annualTotalAssets,annualCurrentLiabilities,annualInvestedCapital,annualTaxRateForCalcs'
    now = int(time.time())
    j = getj(f'https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{sym}'
             f'?type={types}&period1={now - 3 * 365 * 86400}&period2={now}')
    out = {}
    for r in ((j or {}).get('timeseries') or {}).get('result') or []:
        t = (r.get('meta') or {}).get('type', [None])[0]
        vals = [v for v in (r.get(t) or []) if v and v.get('reportedValue')]
        if t and vals:
            out[t] = vals[-1]['reportedValue'].get('raw')  # latest year
    return out


def pct(x):
    return round(x * 100, 1) if isinstance(x, (int, float)) else None


def r2(x):
    return round(x, 2) if isinstance(x, (int, float)) else None


def one(sym, cr):
    y = sym + '.NS'
    s = summary(y, cr)
    if not s:
        return None
    mcap = raw(s, 'price', 'marketCap') or raw(s, 'summaryDetail', 'marketCap')
    fcf = raw(s, 'financialData', 'freeCashflow')
    f = {
        'pe': r2(raw(s, 'summaryDetail', 'trailingPE')),
        'pb': r2(raw(s, 'defaultKeyStatistics', 'priceToBook')),
        'peg': r2(raw(s, 'defaultKeyStatistics', 'pegRatio')),
        'pfcf': r2(mcap / fcf) if mcap and fcf and fcf > 0 else None,
        'roe': pct(raw(s, 'financialData', 'returnOnEquity')),
        'gm': pct(raw(s, 'financialData', 'grossMargins')),
    }
    time.sleep(PAUSE)
    a = annual(y)
    ebit, ta, cl = a.get('annualEBIT'), a.get('annualTotalAssets'), a.get('annualCurrentLiabilities')
    ic, tax = a.get('annualInvestedCapital'), a.get('annualTaxRateForCalcs')
    f['roce'] = pct(ebit / (ta - cl)) if ebit is not None and ta and cl is not None and ta - cl > 0 else None
    f['roic'] = pct(ebit * (1 - (tax or 0)) / ic) if ebit is not None and ic and ic > 0 else None
    return {k: v for k, v in f.items() if v is not None}


def main():
    live = json.load(open(LIVE))
    if live.get('sample'):
        raise SystemExit('live.json is sample data; run update.py first so the stock list is real')
    stocks = [s for s in live.get('stocks', []) if (s.get('mc') or 0) >= MIN_MCAP_CR]
    stocks.sort(key=lambda s: -(s.get('mc') or 0))  # biggest companies first
    try:
        prev = json.load(open(OUT)).get('f', {})
    except Exception:
        prev = {}
    cr = crumb()
    out, done, t0 = {}, 0, time.time()
    for s in stocks:
        if time.time() - t0 > TIME_BUDGET:
            print('time budget reached; keeping earlier figures for the rest')
            break
        try:
            f = one(s['s'], cr)
            if f:
                out[s['s']] = f
        except Exception as e:
            print('skip', s['s'], e)
        done += 1
        if done % 100 == 0:
            print(done, '/', len(stocks), 'with data', len(out))
        time.sleep(PAUSE)
    for k, v in prev.items():
        out.setdefault(k, v)  # companies not reached today keep yesterday's real figures
    if len(out) < 50:
        raise SystemExit(f'only {len(out)} stocks came back; keeping the previous fund.json')
    json.dump({'t': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), 'src': 'Yahoo Finance', 'f': out},
              open(OUT, 'w'), separators=(',', ':'))
    print('saved', len(out), 'stocks')


if __name__ == '__main__':
    main()
