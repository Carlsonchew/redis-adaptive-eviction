"""Audit the raw logs before aggregating. No third-party dependencies."""
from collections import defaultdict
from statistics import mean
from pathlib import Path
import csv, json, random, math, sys
from simulate import WORK, SEEDS, plan, trace, digest

ROOT=Path('results')
def save(name, rows,root=ROOT):
    with (root/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def boot(values):
    r=random.Random(2102)
    means=sorted(mean(r.choices(values,k=len(values))) for _ in range(10000))
    def percentile(p):
        pos=p*(len(means)-1)
        j=int(pos)
        return means[j]+(means[j+1]-means[j])*(pos-j)
    return mean(values),percentile(.025),percentile(.975)

def recovery(hits,target):
    streak=0
    for j,v in enumerate(hits,1):
        streak=streak+1 if v>=target else 0
        if streak>=3: return j*1000
    return None

def latency_alarm(events,t,end):
    return next((u-t for u,d,a in events if t<u<=end and a),None)

def main():
    allrows=[]; pairs=[]; sensitivity=[]; curves=defaultdict(list); grouped=defaultdict(list)
    for k in WORK:
        for seed in SEEDS:
            raw=json.loads((ROOT/'raw'/f'{k}-{seed}.json').read_text())
            assert (raw['kind'],raw['seed'],raw['trace'])==(k,seed,digest(trace(seed,k)))
            runs=raw['runs']
            keys=('policy','capacity','window','threshold','sample')
            assert sorted(tuple(z[f] for f in keys) for z in runs)==sorted(plan(k))
            default={(z['capacity'],z['policy']):z for z in runs if (z['window'],z['threshold'],z['sample'])==(1000,.6,16)}
            for z in runs:
                p,c,w,th,m=(z[f] for f in keys)
                b=z['hits']
                assert len(b)==100 and all(0<=i<=1000 for i in b)
                if k!='offset': assert z['post_miss']==10000-sum(b[40:50])
                fixed=default[c,'fixed']
                target=.95*mean(fixed['hits'][30:40])
                events=[e for e in z['events'] if e[0]>20000]
                eligible=sum(d is not None for t,d,a in events)
                alarms=sum(a for t,d,a in events)
                start=60500 if k=='offset' else 60000
                row=dict(kind=k,seed=seed,**{j:z[j] for j in keys},hit_pct=sum(b)/1000,
                    post_miss=z['post_miss'],post_return_miss=10000-sum(b[45:55]) if k in ('scan','burst') else None,
                    recovery_requests=recovery(b[40:],target) if k=='abrupt' else None,
                    eligible=eligible,alarms=alarms,ineligible_pct=100*(1-eligible/len(events)) if events else None,
                    false_per_100=100*alarms/eligible if eligible and k in ('stable','uniform') else None,
                    detection_delay=latency_alarm(events,start,min(start+10*w,65000 if k=='burst' else 120000)) if k not in ('stable','uniform') else None,
                    gradual_end_delay=latency_alarm(events,80000,80000+10*w) if k=='gradual' else None,
                    seconds=z['seconds'],trace_sha256=raw['trace'])
                allrows.append(row)
                if z is not default[c,p]:
                    sensitivity.append(row)
                    continue
                if p=='monitor': assert z['decisions']==fixed['decisions']
                grouped[k,c,p].append(row)
                if k=='abrupt':
                    for j,x in enumerate(b):
                        curves[c,p,j].append((x,row['recovery_requests']))
            for c in sorted(set(t[0] for t in default)):
                r={p:z['post_miss'] for (cap,p),z in default.items() if cap==c}
                pairs.append(dict(kind=k,seed=seed,capacity=c,**r,delta=r['full']-r['fixed'],
                    interaction=r['full']-r['weight']-r['decay']+r['monitor']))
    save('runs',allrows);save('pairs',pairs);save('sensitivity',sensitivity)
    summary=[]
    for (k,c,p),rs in grouped.items():
        def avg(key):
            vs=[r[key] for r in rs if r[key]!=None]
            return round(mean(vs),5) if vs else None
        summary.append(dict(kind=k,capacity=c,policy=p,n=len(rs),hit_pct=avg('hit_pct'),
            post_miss=avg('post_miss'),post_return_miss=avg('post_return_miss'),
            recovery_count=sum(r['recovery_requests']!=None for r in rs) if k=='abrupt' else None,
            detected=sum(r['detection_delay']!=None for r in rs) if p in ('monitor','full','weight','decay') and k not in ('stable','uniform') else None,
            delay_detected_only=avg('detection_delay'),false_per_100=avg('false_per_100'),ineligible_pct=avg('ineligible_pct')))
    save('summary',sorted(summary,key=lambda x:(x['kind'],x['capacity'],x['policy'])))
    save('curves',[dict(capacity=c,policy=p,block_end=(j+1)*1000+20000,hit_pct=mean(x for x,_ in values)/10,
        recovered_fraction=mean(int(t!=None and t<=(j-39)*1000) for _,t in values) if j>=40 else None)
        for (c,p,j),values in sorted(curves.items())])
    primary=[z for z in pairs if z['kind']=='abrupt' and z['capacity']==5000]
    d=[z['delta'] for z in primary]
    mid,lo,hi=boot(d)
    out=dict(n_runs=len(allrows),requests=len(allrows)*120000,delta_by_seed=d,mean_delta=mid,ci95=[lo,hi])
    (ROOT/'primary.json').write_text(json.dumps(out,indent=2))
    print('TRACE REPLAY | SHA-256 verified for 100 traces |',len(allrows),'runs')
    print('Primary: 5,000 keys | first 10,000 requests after abrupt shift')
    print('Seed     Fixed     WSA-HCE     Difference (misses)')
    for z in primary:
        print(f"{z['seed']:4} {z['fixed']:9} {z['full']:11} {z['delta']:+12}")
    print(f'Mean full minus fixed: {mid:+.2f} misses | paired bootstrap 95% CI [{lo:.2f}, {hi:.2f}]')
    for row in sorted(summary,key=lambda x:x['policy']):
        if row['kind']=='abrupt' and row['capacity']==5000:
            print(f"{row['policy']:9}  hit {row['hit_pct']:7.3f}%   early misses {row['post_miss']:7.1f}  recovered {row['recovery_count']}/10")

if __name__=='__main__': main()
