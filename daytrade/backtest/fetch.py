import json, sys, time, urllib.request, os
syms = open(sys.argv[1]).read().split()
os.makedirs('data', exist_ok=True)
def get(s, interval, rng):
    for host in ('query2','query1'):
        try:
            req = urllib.request.Request(f"https://{host}.finance.yahoo.com/v8/finance/chart/{s}?interval={interval}&range={rng}&includePrePost=false", headers={'User-Agent':'Mozilla/5.0'})
            return urllib.request.urlopen(req, timeout=30).read()
        except Exception as e:
            err = e; time.sleep(2)
    print('fail', s, err)
for s in syms:
    for iv, rng in (('5m','60d'),('1d','1y')):
        p = f'data/{s}_{iv}.json'
        if os.path.exists(p): continue
        b = get(s, iv, rng)
        if b: open(p,'wb').write(b)
        time.sleep(0.25)
