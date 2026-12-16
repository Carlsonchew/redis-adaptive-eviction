"""Post-processing replay of the planned resident-set overlap check."""
import hashlib, json
from pathlib import Path
from simulate import trace, SEEDS, policy
from analyze import save

def one(seed):
    src=json.loads(Path(f'results/raw/abrupt-{seed}.json').read_text())
    original={r['policy']:r['decisions'] for r in src['runs'] if
              (r['capacity'],r['window'],r['threshold'],r['sample'])==(5000,1000,.6,16)}
    a,b=[policy(n,5000,seed+1000000) for n in ('fixed','full')]
    x,y=bytearray(),bytearray()
    out=[]
    for t,k in enumerate(trace(seed,'abrupt'),1):
        x.append(a.access(k,t))
        y.append(b.access(k,t))
        if t>=20000 and t%1000==0:
            shared=len(a.data.keys() & b.data.keys())
            out.append(dict(seed=seed,block_end=t,intersection=shared,
                jaccard=shared/(len(a.data)+len(b.data)-shared),
                extra_misses=sum(x[-1000:])-sum(y[-1000:])))
    assert hashlib.sha256(x).hexdigest()==original['fixed']
    assert hashlib.sha256(y).hexdigest()==original['full']
    return out

if __name__=='__main__':
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(3) as pool:
        rows=[row for block in pool.map(one,SEEDS) for row in block]
    save('overlap',rows)
    for lower in [55000,60000,65000]:
        slab=[r for r in rows if lower<r['block_end']<=lower+5000]
        print(lower+1,lower+5000,'mean extra misses',sum(r['extra_misses'] for r in slab)/10,
              'mean Jaccard',round(sum(r['jaccard'] for r in slab)/len(slab),5))
    print('All 20 hit-sequence digests verified.')
