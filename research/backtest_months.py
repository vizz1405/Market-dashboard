import pickle,pandas as pd,numpy as np
P=pickle.load(open('P.pkl','rb'))
C=pd.DataFrame({s:d.close_a for s,d in P.items() if s not in('SPY','QQQ','IBIT')}).sort_index()
R=pd.DataFrame({s:d.close for s,d in P.items()}).sort_index()
spy=P['SPY'].close_a
M=C.resample('ME').last(); Mspy=spy.resample('ME').last()
sma200=C.rolling(200).mean().resample('ME').last()
spy10=Mspy.rolling(10).mean()
mom=M.shift(1)/M.shift(12)-1
mom6=M.shift(1)/M.shift(6)-1
ret=M.shift(-1)/M-1
def run(top=5,look=mom,keep=15,trend=True,cost=0.001):
    held=[]; eq=[1.0]; dates=[]; turn=0
    for d in M.index[13:-1]:
        if d<pd.Timestamp('2016-01-01'): continue
        ok=(Mspy[d]>spy10[d]) if trend else True
        elig=look.loc[d][(M.loc[d]>sma200.loc[d])&(R.resample('ME').last().loc[d]>=5)].dropna().sort_values(ascending=False)
        if not ok: new=[]
        else:
            rank=list(elig.index)
            new=[s for s in held if s in rank[:keep]]
            for s in rank:
                if len(new)>=top: break
                if s not in new: new.append(s)
        ch=len(set(new)^set(held)); turn+=ch
        r=ret.loc[d,new].mean() if new else 0.0
        eq.append(eq[-1]*(1+np.nan_to_num(r)-cost*ch/max(top,1))); dates.append(d); held=new
    e=pd.Series(eq[1:],index=dates)
    yrs=(e.index[-1]-e.index[0]).days/365.25
    cagr=e.iloc[-1]**(1/yrs)-1; dd=(e/e.cummax()-1).min()
    return cagr,dd,turn/yrs,e
def bh(series):
    s=series[series.index>='2015-12-31']; s=s/s.iloc[0]; yrs=(s.index[-1]-s.index[0]).days/365.25
    return s.iloc[-1]**(1/yrs)-1,(s/s.cummax()-1).min()
print('SPY buy-hold CAGR %.1f%% maxDD %.0f%%'%tuple(x*100 for x in bh(Mspy)))
ew=ret.loc['2016':].mean(axis=1).fillna(0); e=(1+ew).cumprod(); 
print('Equal-weight all 188 stocks (survivors) CAGR %.1f%% maxDD %.0f%%'%((e.iloc[-1]**(1/((e.index[-1]-e.index[0]).days/365.25))-1)*100,(e/e.cummax()-1).min()*100))
for name,kw in [('mom12 top5 trend',{}),('mom12 top5 no trend',dict(trend=False)),('mom12 top3 trend',dict(top=3,keep=10)),('mom6 top5 trend',dict(look=mom6)),('mom12 top10 trend',dict(top=10,keep=25))]:
    c,dd,t,e=run(**kw); a=e[e.index<'2021-01-01']; b=e[e.index>='2021-01-01']
    def cg(x): return (x.iloc[-1]/x.iloc[0])**(365.25/(x.index[-1]-x.index[0]).days)-1
    print(f"{name:22s} CAGR {c:+.1%} maxDD {dd:.0%} swaps/yr {t:.0f} | 2016-20 {cg(a):+.1%} 2021-26 {cg(b):+.1%}")
c,dd,t,e=run(); e.to_pickle('mom_eq.pkl')
s=Mspy[Mspy.index>='2016-01-31']; print('SPY halves', (s['2020-12-31']/s.iloc[0])**(1/5)-1, (s.iloc[-1]/s['2020-12-31'])**(1/((s.index[-1]-pd.Timestamp('2020-12-31')).days/365.25))-1)
