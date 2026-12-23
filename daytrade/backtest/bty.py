import pickle, pandas as pd, numpy as np, itertools
I,D=pickle.load(open('bars.pkl','rb'))
COST=0.0003
EXIT='15:50'
# daily features (use prior day values)
feat={}
for s,d in D.items():
    d=d.copy(); d.index=d.index.date
    tr=pd.concat([d.high-d.low,(d.high-d.close.shift()).abs(),(d.low-d.close.shift()).abs()],axis=1).max(axis=1)
    f=pd.DataFrame({'atr':tr.rolling(14).mean(),'sma20':d.close.rolling(20).mean(),'sma50':d.close.rolling(50).mean(),'c':d.close,'v20':d.volume.rolling(20).mean()}).shift(1)
    f['prevc']=d.close.shift(1)
    feat[s]=f
spy=I['SPY']
def sessions(s):
    df=I[s]; out={}
    for day,g in df.groupby(df.index.date):
        g=g[(g.index.time>=pd.Timestamp('09:30').time())&(g.index.time<pd.Timestamp('16:00').time())]
        if len(g)>=70: out[day]=g
    return out
S={s:sessions(s) for s in I}
spyS=S['SPY']
def run(orm=15, stop='mid', tgt=2.0, rvmin=0, top=5, mkt=None, trend=None, greenOR=False, partial=False, maxprice=375, last_entry='15:30'):
    nb=orm//5; trades=[]
    days=sorted(spyS)
    # OR volume history per symbol
    for day in days:
        cands=[]
        for s,ss in S.items():
            if s in('SPY','QQQ') or day not in ss: continue
            g=ss[day]; o=g.iloc[:nb]
            hist=[ss[d].iloc[:nb].volume.sum() for d in ss if d<day][-14:]
            if len(hist)<10: continue
            rv=o.volume.sum()/np.mean(hist)
            f=feat[s].loc[day] if day in feat[s].index else None
            if f is None or np.isnan(f.atr): continue
            if rv<rvmin: continue
            if greenOR and o.close.iloc[-1]<=o.open.iloc[0]: continue
            if trend=='sma20' and not f.prevc>f.sma20: continue
            if trend=='sma50' and not f.prevc>f.sma50: continue
            hi,lo=o.high.max(),o.low.min(); mid=(hi+lo)/2
            rest=g.iloc[nb:]
            hit=None
            for t,b in rest.iterrows():
                if (t+pd.Timedelta(minutes=5)).time()>pd.Timestamp(last_entry).time(): break
                if b.close>hi: hit=t; break
            if hit is None: continue
            e=rest.loc[hit].close
            if e>maxprice: continue
            if mkt=='spy_up':
                sg=spyS[day]; sp=sg[sg.index<=hit].close.iloc[-1]
                if not sp>sg.open.iloc[0]: continue
            if mkt=='spy_trend':
                fs=feat['SPY'].loc[day]
                if not fs.prevc>fs.sma20: continue
            st={'mid':mid,'low':lo,'atr10':e-0.1*f.atr,'atr25':e-0.25*f.atr}[stop]
            r=e-st
            if r<=e*0.001: continue
            cands.append((rv,s,hit,e,st,r,g))
        cands.sort(key=lambda x:-x[0])
        for rv,s,hit,e,st,r,g in cands[:top]:
            after=g[g.index>hit]; tp=e+tgt*r if tgt else None
            exitp=None; half=None; cur=st
            for t,b in after.iterrows():
                if t.time()>=pd.Timestamp(EXIT).time(): exitp=b.close; break
                if b.low<=cur: exitp=min(cur,b.open); break
                if partial and half is None and b.high>=e+r: half=e+r; cur=e
                if tp and b.high>=tp: exitp=tp; break
            if exitp is None: exitp=after.close.iloc[-1]
            pnl=(exitp-e) if half is None else 0.5*(half-e)+0.5*(exitp-e)
            pnl-=COST*2*e
            trades.append(dict(day=day,s=s,rv=rv,R=pnl/r,pct=pnl/e,hit=hit,out=t))
    return pd.DataFrame(trades)
def summ(t):
    if len(t)==0: return 'none'
    byday=t.groupby('day').R.sum()
    return f"n={len(t):4d} win={ (t.R>0).mean():.0%} avgR={t.R.mean():+.3f} totR={t.R.sum():+7.1f} posdays={(byday>0).mean():.0%} worstday={byday.min():+.1f}R"
if False:
    import sys
    base=dict(orm=15,stop='mid',tgt=2.0,rvmin=0,top=5)
    tests={
     'A skill default (15m OR, stop mid, 2R, top5 by RV)':{},
     'B +RV>=2':dict(rvmin=2),
     'C +RV>=2 +SPY up on day':dict(rvmin=2,mkt='spy_up'),
     'D +RV>=2 +SPY up +stock>sma20':dict(rvmin=2,mkt='spy_up',trend='sma20'),
     'E D + hold to close (no target)':dict(rvmin=2,mkt='spy_up',trend='sma20',tgt=None),
     'F D + sell half at 1R, stop to breakeven, rest 2R':dict(rvmin=2,mkt='spy_up',trend='sma20',partial=True),
     'G D + stop OR low':dict(rvmin=2,mkt='spy_up',trend='sma20',stop='low'),
     'H 5m OR, stop 10%ATR, to close, RV>=2 (paper-style)':dict(orm=5,stop='atr10',tgt=None,rvmin=2),
     'I 5m OR, RV>=2, green, spy_up, stop mid, 2R':dict(orm=5,rvmin=2,greenOR=True,mkt='spy_up'),
     'J D + entries by 11:00 only':dict(rvmin=2,mkt='spy_up',trend='sma20',last_entry='11:00'),
     'K D + 3R target':dict(rvmin=2,mkt='spy_up',trend='sma20',tgt=3.0),
     'L D + top 2 only':dict(rvmin=2,mkt='spy_up',trend='sma20',top=2),
    }
    for k,v in tests.items():
        a=dict(base); a.update(v); t=run(**a)
        t.to_pickle(f'res_{k[0]}.pkl')
        print(k.ljust(52), summ(t), flush=True)
import sys
EXIT=sys.argv[1]
a=dict(orm=5,stop='mid',tgt=2.0,rvmin=2,greenOR=True,mkt='spy_up',last_entry='11:00',partial=True,top=999)
t=run(**a)
for maxn in (1,2,3):
    rows=[]
    for day,g in t.sort_values('hit').groupby('day'):
        free=None; n=0
        for _,r in g.iterrows():
            if n>=maxn: break
            if free is None or r.hit>=free: rows.append(r); free=r.out; n+=1
    q=pd.DataFrame(rows); print('earliest-first one at a time, max',maxn, summ(q))
    days=sorted(q.day.unique()); m=days[len(days)//2]; print('   halves',round(q[q.day<=m].R.mean(),3),round(q[q.day>m].R.mean(),3))
print('all qualifying', summ(t))
h=(t.out-t.hit).dt.total_seconds()/60
print('hold minutes median',h.median(),'p25',h.quantile(.25),'p75',h.quantile(.75))
print('per day signals', t.groupby('day').size().describe()[['mean','50%','max']].to_dict(), 'days with none', len(set(sorted(spyS))-set(t.day)), 'of', len(spyS))
print('avg pct move per trade', t.pct.mean())
