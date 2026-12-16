"""Reproducible trace replay. Only this evaluator sees the intervention labels."""
import argparse, bisect, csv, hashlib, json, math, os, platform, random, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import accumulate
from pathlib import Path
from functools import lru_cache
from datetime import datetime, timezone
from policies import POLICIES, policy

WORK = ('abrupt','stable','scan','burst','partial','gradual','mixed','uniform','reverse','offset')
WARM, TOTAL = 20000,120000
SEEDS = range(101,111)
@lru_cache(None)
def cdf():
    return list(accumulate(1/i for i in range(1,100001)))

def trace(seed,kind):
    assert kind in WORK
    r=random.Random(seed)
    ids=list(range(100000))
    r.shuffle(ids)
    c=cdf()
    ranks=[bisect.bisect_left(c,r.random()*c[-1]) for _ in range(TOTAL)]
    if kind=='uniform':
        ranks=[r.randrange(len(ids)) for _ in ranks]
    if kind in ('scan','mixed'):
        j=30000 if kind=='mixed' else 60000
        ranks[j:j+5000]=r.sample(range(50000,100000),5000)
    if kind not in ('stable','uniform','scan'):
        k=50 if kind=='partial' else 100
        for j in range(60500 if kind=='offset' else 60000,65000 if kind=='burst' else TOTAL):
            x=ranks[j]
            if kind=='reverse':
                if x<20: ranks[j]=19-x
                continue
            if kind=='gradual' and j<80000 and r.random()>=(j-60000)/19999:
                continue
            if x<k: ranks[j]+=50000
            elif 50000<=x<50000+k: ranks[j]-=50000
    return [ids[i] for i in ranks]

def digest(xs):
    return hashlib.sha256(','.join(map(str,xs)).encode()).hexdigest()

def plan(kind):
    plans=[(p,5000,1000,.60,16) for p in POLICIES]
    if kind=='abrupt':
        plans.extend((p,c,1000,.60,16) for c in (1000,10000,20000) for p in POLICIES)
        for w,theta,m in [(500,.60,16),(2000,.60,16),(1000,.45,16),(1000,.75,16),(1000,.60,8),(1000,.60,32)]:
            plans.append(('full',5000,w,theta,m))
            if theta==.60: plans.append(('fixed',5000,w,theta,m))
    return plans

def one(job):
    seed,kind,folder=job
    path=Path(folder)/f'{kind}-{seed}.json'
    xs=trace(seed,kind)
    seq=plan(kind)
    random.Random(seed+12345).shuffle(seq)
    records=[]
    for name,cap,w,theta,m in seq:
        p=policy(name,cap,seed+1000000,window=w,threshold=theta,sample=m)
        start=time.perf_counter()
        hits=bytes(p.access(x,t) for t,x in enumerate(xs,1))
        seconds=time.perf_counter()-start
        split=60500 if kind=='offset' else 60000
        block=[sum(hits[j:j+1000]) for j in range(WARM,TOTAL,1000)]
        events=p.det.events if getattr(p,'det',None) else []
        records.append(dict(policy=name,capacity=cap,window=w,threshold=theta,sample=m,
            hits=block,decisions=hashlib.sha256(hits).hexdigest(),events=events,
            post_miss=10000-sum(hits[split:split+10000]),seconds=round(seconds,6)))
    for row in records:
        if row['policy']=='monitor':
            base=next(z for z in records if z['policy']=='fixed' and z['capacity']==row['capacity']
                      and z['window']==1000 and z['sample']==16)
            if row['decisions']!=base['decisions']: raise RuntimeError('monitor divergence')
    path.write_text(json.dumps(dict(seed=seed,kind=kind,trace=digest(xs),runs=records)))
    return path.name,len(seq)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--workers',type=int,default=4)
    ap.add_argument('--pilot',action='store_true')
    ap.add_argument('--resume',action='store_true')
    args=ap.parse_args()
    root=Path('pilot' if args.pilot else 'results')
    folder=root/'raw'
    folder.mkdir(exist_ok=True,parents=True)
    jobs=[(s,k,str(folder)) for s in (range(1,4) if args.pilot else SEEDS) for k in WORK]
    if args.resume: jobs=[j for j in jobs if not (folder/f'{j[1]}-{j[0]}.json').exists()]
    metadata=dict(utc=datetime.now(timezone.utc).isoformat(),python=sys.version,system=platform.platform(),
                  cpu=platform.processor(),workers=args.workers,source={p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
                  for p in ('simulate.py','policies.py')})
    (root/'environment.json').write_text(json.dumps(metadata,indent=2))
    print(metadata,flush=True)
    start=time.monotonic()
    total=0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures=[pool.submit(one,j) for j in jobs]
        for f in as_completed(futures):
            filename,n=f.result()
            total+=n
            print(f'{filename} : {n} policies/configurations, {total} completed, elapsed {time.monotonic()-start:.1f}s',flush=True)
    print('TRACE REPLAY COMPLETE',total,'runs',total*TOTAL,'requests',flush=True)
if __name__=='__main__': main()
