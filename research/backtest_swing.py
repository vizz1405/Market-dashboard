import pickle,pandas as pd,numpy as np
P=pickle.load(open('P.pkl','rb')); spy=P['SPY']
COST=0.001
spy200=spy.close_a.rolling(200).mean(); spyok=(spy.close_a>spy200)
def rsi(c,n):
    d=c.diff(); u=d.clip(lower=0); l=-d.clip(upper=0)
    au=u.ewm(alpha=1/n,adjust=False).mean(); al=l.ewm(alpha=1/n,adjust=False).mean()
    return 100-100/(1+au/al)
res={}
def trades_for(rule):
    T=[]
    for s,df in P.items():
        if s in('SPY','QQQ','IBIT') or len(df)<300: continue
        c=df.close_a; o=df.open_a; h=df.high_a; l=df.low_a; raw=df.close
        sma200=c.rolling(200).mean(); sma50=c.rolling(50).mean(); sma5=c.rolling(5).mean()
        vol20=(df.volume*raw).rolling(20).mean()
        liq=(raw>=5)&(vol20>=2e7)
        so=spyok.reindex(df.index).fillna(False)
        if rule.startswith('flag'):
            up=c.shift(5)/c.shift(15)-1; rng=c.rolling(5).max()/c.rolling(5).min()-1
            sig=(up>0.10)&(rng<0.05)&liq
            if rule=='flag_mkt': sig&=so&(c>sma200)
        elif rule.startswith('rsi2'):
            r2=rsi(c,2); sig=(c>sma200)&(r2<10)&liq
            if rule=='rsi2_mkt': sig&=so
        elif rule.startswith('bo'):
            sig=(c>=c.rolling(50).max())&(c>sma200)&liq&so
        elif rule=='rand':
            sig=liq&(np.random.RandomState(len(s)).rand(len(c))<0.02)
        idx=np.where(sig.values)[0]; nxt=-1
        cv,ov,lv=c.values,o.values,l.values
        for i in idx:
            if i<=nxt or i+1>=len(c): continue
            b=ov[i+1]; j=i+1; how='end'
            if rule.startswith('flag') or rule=='rand':
                stop=b*0.85; end=min(i+61,len(c)-1)
                for j in range(i+1,end+1):
                    if lv[j]<=stop: sp=min(stop,ov[j]); how='stop'; break
                else: sp=cv[end]; j=end
            elif rule.startswith('rsi2'):
                s5=sma5.values; end=min(i+11,len(c)-1)
                for j in range(i+1,end+1):
                    if cv[j]>s5[j]: sp=cv[j]; how='ma5'; break
                else: sp=cv[end]; j=end
            elif rule.startswith('bo'):
                # trailing: sell on close below 50-day sma, or 20% stop
                s50=sma50.values; stop=b*0.8; end=len(c)-1
                for j in range(i+1,end+1):
                    if lv[j]<=stop: sp=min(stop,ov[j]); how='stop'; break
                    if cv[j]<s50[j]: sp=cv[j]; how='ma50'; break
                else: sp=cv[end]
            spy_ret=spy.close_a.reindex(df.index).values
            sr=spy_ret[j]/spy_ret[i+1]-1 if not np.isnan(spy_ret[i+1]) else np.nan
            T.append(dict(s=s,d=df.index[i+1],days=j-(i+1),ret=sp/b-1-COST,spy=sr,how=how)); nxt=j
    return pd.DataFrame(T)
def summ(t,name):
    t=t[t.d>='2016-01-01']
    a=t[t.d<'2021-01-01']; b=t[t.d>='2021-01-01']
    ex=(t.ret-t.spy)
    print(f"{name:10s} n={len(t):5d} avg={t.ret.mean():+.2%} med={t.ret.median():+.2%} win={(t.ret>0).mean():.0%} days={t.days.mean():5.1f} vsSPY={ex.mean():+.2%} worst5%={t.ret.quantile(.05):+.1%} | 2016-20 {a.ret.mean():+.2%} (vsSPY {(a.ret-a.spy).mean():+.2%}) 2021-26 {b.ret.mean():+.2%} (vsSPY {(b.ret-b.spy).mean():+.2%})",flush=True)
for r in ['rand','flag','flag_mkt','rsi2','rsi2_mkt','bo']:
    t=trades_for(r); t.to_pickle(f't_{r}.pkl'); summ(t,r)
