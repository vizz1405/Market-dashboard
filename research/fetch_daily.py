import json,sys,time,urllib.request,os
from concurrent.futures import ThreadPoolExecutor
syms=open(sys.argv[1]).read().split()
def get(s):
    p=f'd/{s}.json'
    if os.path.exists(p): return
    for h in ('query2','query1'):
        try:
            b=urllib.request.urlopen(urllib.request.Request(f"https://{h}.finance.yahoo.com/v8/finance/chart/{s}?range=12y&interval=1d&events=div%7Csplit",headers={'User-Agent':'Mozilla/5.0'}),timeout=40).read()
            open(p,'wb').write(b); return
        except Exception as e: time.sleep(2)
    print('fail',s)
with ThreadPoolExecutor(6) as ex: list(ex.map(get,syms))
