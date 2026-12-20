import json, glob, os, pandas as pd, numpy as np, pickle
def load(p):
    j=json.load(open(p))['chart']['result'][0]
    q=j['indicators']['quote'][0]
    df=pd.DataFrame({k:q[k] for k in ('open','high','low','close','volume')}, index=pd.to_datetime(j['timestamp'],unit='s',utc=True).tz_convert('America/New_York'))
    return df.dropna()
I={};D={}
for p in glob.glob('data/*_5m.json'):
    s=os.path.basename(p)[:-8]
    try:
        I[s]=load(p); D[s]=load(f'data/{s}_1d.json')
    except Exception as e: print(s,e)
pickle.dump((I,D),open('bars.pkl','wb'))
print(len(I), I['SPY'].index[0], I['SPY'].index[-1])
