"""Independent re-execution of an archived case and cross-check of all primary deltas."""
import json,sys,hashlib,platform
from pathlib import Path
from simulate import trace,digest
from policies import policy
from statistics import mean

def main():
    print('Python',sys.version.split()[0],platform.system(), '| trace replay, no Redis server')
    root=Path('results')
    meta=json.loads((root/'environment.json').read_text())
    for file,h in meta['source'].items():
        assert hashlib.sha256(Path(file).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==h
    print('Source hashes match the original simulation.')
    diff=[]
    for seed in range(101,111):
        raw=json.loads((root/'raw'/f'abrupt-{seed}.json').read_text())
        runs={z['policy']:z for z in raw['runs'] if (z['capacity'],z['sample'],z['window'],z['threshold'])==(5000,16,1000,.6)}
        diff.append(sum(runs['fixed']['hits'][40:50])-sum(runs['full']['hits'][40:50]))
        if seed!=101:continue
        xs=trace(seed,'abrupt')
        assert digest(xs)==raw['trace']
        print('Seed',seed,'| abrupt | 120,000 requests | 5,000 slots | trace SHA-256')
        print(raw['trace'])
        for name in ('arc','lru','lfu','random','fixed','monitor','weight','decay','full'):
            p=policy(name,5000,seed+1000000)
            hits=bytes(p.access(x,t) for t,x in enumerate(xs,1))
            assert hashlib.sha256(hits).hexdigest()==runs[name]['decisions']
            print(f'{name:9s}  {sum(hits[20000:]):6} measured hits   {10000-sum(hits[60000:70000])} early misses   SHA-256 OK')
        for t,d,alarm in p.det.events:
            if 59000<=t<=62000: print(f'Request {t}: turnover {d:.4f}   alarm {alarm}')
    assert diff==json.loads((root/'primary.json').read_text())['delta_by_seed']
    print('All 10 paired differences verified. Mean:',mean(diff))
if __name__=='__main__':main()
