from bt import *
base=dict(orm=15,stop='mid',tgt=2.0,rvmin=0,top=5)
tests={
 'M 5m OR,RV2,green,spyup,2R,by11':dict(orm=5,rvmin=2,greenOR=True,mkt='spy_up',last_entry='11:00'),
 'N M + stock>sma20':dict(orm=5,rvmin=2,greenOR=True,mkt='spy_up',last_entry='11:00',trend='sma20'),
 'O M + top3':dict(orm=5,rvmin=2,greenOR=True,mkt='spy_up',last_entry='11:00',top=3),
 'P 15m D+by11+green':dict(rvmin=2,mkt='spy_up',trend='sma20',last_entry='11:00',greenOR=True),
 'Q M no target hold to close':dict(orm=5,rvmin=2,greenOR=True,mkt='spy_up',last_entry='11:00',tgt=None),
 'R M + partial':dict(orm=5,rvmin=2,greenOR=True,mkt='spy_up',last_entry='11:00',partial=True),
 'S I rv>=3':dict(orm=5,rvmin=3,greenOR=True,mkt='spy_up'),
}
for k,v in tests.items():
    a=dict(base); a.update(v); t=run(**a)
    days=sorted(t.day.unique()); 
    h1=t[t.day<=days[len(days)//2]]; h2=t[t.day>days[len(days)//2]]
    print(k.ljust(34), summ(t), '| 1st half avgR %+.3f n=%d | 2nd %+.3f n=%d'%(h1.R.mean(),len(h1),h2.R.mean(),len(h2)), flush=True)
    t.to_pickle(f'res_{k[0]}.pkl')
for k in 'IJ':
    t=pd.read_pickle(f'res_{k}.pkl'); days=sorted(t.day.unique()); m=days[len(days)//2]
    print(k,'halves', round(t[t.day<=m].R.mean(),3), round(t[t.day>m].R.mean(),3))
