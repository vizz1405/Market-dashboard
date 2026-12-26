import pickle,pandas as pd,numpy as np,sys
P=pickle.load(open('P.pkl','rb'))
P['SPY']=pickle.load(open('/root/bt2/P.pkl','rb'))['SPY']
def univ(file): return [s for s in open(file).read().split() if s in P]
def run(names, idx, cost, minval, start='2016-01-01'):
    ix=P[idx].close_a; ok=(ix>ix.rolling(200).mean())
    out={}
    for rule in ('rand','bo'):
        T=[]
        for s in names:
            df=P[s]
            if len(df)<300: continue
            c=df.close_a.values; o=df.open_a.values; l=df.low_a.values
            cs=df.close_a; s200=cs.rolling(200).mean(); s50=cs.rolling(50).mean().values
            val=(df.close*df.volume).rolling(20).mean()
            liq=(val>=minval)
            so=ok.reindex(df.index).ffill().fillna(False)
            if rule=='bo': sig=((cs>=cs.rolling(50).max())&(cs>s200)&liq&so).values
            else: sig=(liq&(np.random.RandomState(len(s)).rand(len(c))<0.02)).values
            nxt=-1
            for i in np.where(sig)[0]:
                if i<=nxt or i+1>=len(c): continue
                b=o[i+1]
                if not b>0: continue
                if rule=='bo':
                    stop=b*0.8
                    for j in range(i+1,len(c)):
                        if l[j]<=stop: sp=min(stop,o[j]); break
                        if c[j]<s50[j]: sp=c[j]; break
                    else: sp=c[-1]; j=len(c)-1
                else:
                    stop=b*0.85; end=min(i+61,len(c)-1)
                    for j in range(i+1,end+1):
                        if l[j]<=stop: sp=min(stop,o[j]); break
                    else: sp=c[end]; j=end
                T.append(dict(s=s,d=df.index[i+1],days=j-i-1,ret=sp/b-1-cost)); nxt=j
        t=pd.DataFrame(T); t=t[t.d>=start]; out[rule]=t
    return out
def months(names, idx, cost, top=10, keep=25):
    C=pd.DataFrame({s:P[s].close_a for s in names}).sort_index().ffill(limit=5)
    M=C.resample('ME').last(); I=P[idx].close_a.resample('ME').last(); I10=I.rolling(10).mean()
    s200=C.rolling(200).mean().resample('ME').last(); mom=M.shift(1)/M.shift(12)-1; ret=M.shift(-1)/M-1
    held=[];eq=[1.0];ds=[]
    for d in M.index[13:-1]:
        if d<pd.Timestamp('2016-01-01'): continue
        if I[d]>I10[d]:
            el=mom.loc[d][(M.loc[d]>s200.loc[d])].dropna().sort_values(ascending=False); rk=list(el.index)
            new=[s for s in held if s in rk[:keep]]
            for s in rk:
                if len(new)>=top: break
                if s not in new: new.append(s)
        else: new=[]
        ch=len(set(new)^set(held)); r=np.nan_to_num(ret.loc[d,new].mean()) if new else 0
        eq.append(eq[-1]*(1+r-cost*ch/top)); ds.append(d); held=new
    e=pd.Series(eq[1:],index=ds); ew=(1+ret.loc['2016':].mean(axis=1).fillna(0)).cumprod()
    ib=I[I.index>='2015-12-31']; ib=ib/ib.iloc[0]
    def cg(x): return (x.iloc[-1]/x.iloc[0])**(365.25/(x.index[-1]-x.index[0]).days)-1
    def dd(x): return (x/x.cummax()-1).min()
    a=e[:'2020-12-31']; b=e['2020-12-31':]
    return f"months top{top}: CAGR {cg(e):+.1%} maxDD {dd(e):.0%} | 2016-20 {cg(a):+.1%} 2021-26 {cg(b):+.1%} || equal-weight all {cg(ew):+.1%} (DD {dd(ew):.0%}) | index {cg(ib):+.1%} (DD {dd(ib):.0%})"
for name,f,idx,cost,mv,top in [('SG','sg.txt','^STI',0.004,1e6,5),('CN','cn.txt','000001.SS',0.003,1e8,10),('ADR','adr.txt','SPY',0.001,2e7,5)]:
    u=[s for s in univ(f) if not s.startswith('^') and s not in('ES3.SI','000001.SS','KWEB','FXI','MCHI')]
    o=run(u,idx,cost,mv)
    print(f"== {name}: {len(u)} stocks")
    for r,t in o.items():
        a=t[t.d<'2021'];b=t[t.d>='2021']
        print(f"  {r:4s} n={len(t):4d} avg={t.ret.mean():+.2%} perday={t.ret.mean()/max(t.days.mean(),1):+.3%} win={(t.ret>0).mean():.0%} days={t.days.mean():.0f} | 2016-20 {a.ret.mean():+.2%} 2021-26 {b.ret.mean():+.2%} | yrs {t.groupby(t.d.dt.year).ret.mean().round(3).to_dict()}")
    print(' ',months(u,idx,cost,top=top,keep=top*2+5 if top==5 else 25))
