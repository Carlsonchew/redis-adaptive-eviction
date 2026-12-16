"""Exploratory, post-hoc matched-state diagnostic. Never replaces the original endpoint."""
import copy,json,statistics
from pathlib import Path
from simulate import trace, SEEDS
from policies import policy
from analyze import save
def main():
    out=[]
    for seed in SEEDS:
        xs=trace(seed,'abrupt')
        start=policy('monitor',5000,seed+1000000)
        for t,x in enumerate(xs[:60000],1):start.access(x,t)
        values={}
        for name in ('fixed','weight','decay','full'):
            p=copy.deepcopy(start)
            # Do not respond to the pre-shift alarm at 60000 in any branch.
            p.name=name
            h=[p.access(x,t) for t,x in enumerate(xs[60000:70000],60001)]
            values[name]=10000-sum(h)
            values[name+'_first']=1000-sum(h[:1000])
        assert len({values[p+'_first'] for p in ('fixed','weight','decay','full')})==1
        original=json.loads(Path(f'results/raw/abrupt-{seed}.json').read_text())
        z=next(z for z in original['runs'] if z['policy']=='fixed' and z['capacity']==5000 and z['window']==1000 and z['sample']==16)
        assert values['fixed']==z['post_miss']
        out.append(dict(seed=seed,alarms_before=sum(a for t,d,a in start.det.events),
            alarm_at_60000=start.det.events[-1][2],**values,delta=values['full']-values['fixed']))
    save('matched_state',out)
    print('Exploratory only | identical state through request 60,000')
    for z in out: print('Seed',z['seed'],'prior alarms',z['alarms_before'],'matched delta',z['delta'])
    print('Alarm at 60000:',sum(z['alarm_at_60000'] for z in out),'of 10')
    for p in ('fixed','weight','decay','full','delta'):
        print(p,statistics.mean(z[p] for z in out))
if __name__=='__main__': main()
