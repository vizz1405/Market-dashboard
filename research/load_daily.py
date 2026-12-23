import json,glob,os,pandas as pd,numpy as np,pickle
P={}
for p in glob.glob('d/*.json'):
    s=os.path.basename(p)[:-5]
    try:
        r=json.load(open(p))['chart']['result'][0]; q=r['indicators']['quote'][0]
        adj=r['indicators'].get('adjclose',[{}])[0].get('adjclose')
        df=pd.DataFrame({k:q[k] for k in ('open','high','low','close','volume')},index=pd.to_datetime(r['timestamp'],unit='s').normalize())
        df['adj']=adj if adj else df.close
        df=df.dropna(subset=['open','high','low','close']); df=df[~df.index.duplicated(keep='last')]
        f=df.adj/df.close
        for k in('open','high','low','close'): df[k+'_a']=df[k]*f
        P[s]=df
    except Exception as e: print(s,e)
pickle.dump(P,open('P.pkl','wb')); print(len(P), P['SPY'].index[0])
