"""Generate a live-only report when all 150 archived measurements exist."""
import csv, json, html
from pathlib import Path
from statistics import mean
from live import MODES
from simulate import SEEDS
from analyze import save

def report(folder):
    data=[]
    for kind in ('stable','abrupt','scan'):
        for policy in MODES:
            runs=[]
            for seed in SEEDS:
                row=json.loads((folder/f'{seed}-{kind}-{policy}.json').read_text())
                assert (row['seed'],row['kind'],row['mode'])==(seed,kind,policy)
                assert row['measured']==100000
                assert row['hits']==sum(row['hit_blocks'])
                runs.append(row)
            data.append(dict(kind=kind,policy=policy,hit_pct=mean(r['hits']/1000 for r in runs),
                early_misses=mean(r['post_miss'] for r in runs),
                **{k:mean(r[k] for r in runs) for k in ('requests_s','p50_us','p95_us','p99_us',
                    'boundary_mean_us','client_cpu_s','server_cpu_s','server_used','client_rss','resident','evictions')}))
    save('summary',data,folder)
    meta=json.loads((folder/'environment.json').read_text())
    h="""<!DOCTYPE html><meta charset="utf-8"><title>Redis execution</title>
    <style>body{font:18px system-ui;color:#162f47;margin:36px}td,th{text-align:right;padding:6px 14px}
    th{background:#143853;color:white}tr:nth-child(even){background:#edf4f7}
    i{display:inline-block;background:#07796c;height:11px;margin-left:12px}</style>
    <h1>Live Redis • 150 runs</h1><p>Ten paired seeds per condition. Times in microseconds.
    Hit rate bars use a 0–100% scale.</p>"""
    h+='<p>'+html.escape(meta['redis'])+'</p><table><tr>'+''.join('<th>'+k+'</th>' for k in
        ['Trace','Policy','Hit rate','Misses, 60–70k','Req/s','p50','p95','p99','Evictions'])+'</tr>'
    for row in data:
        h+='<tr><td>'+row['kind']+'</td><td>'+row['policy']+'</td>'
        h+=f"""<td>{row['hit_pct']:.2f}%<i style="width:{row['hit_pct']*1.8}px"></i></td>"""
        h+=''.join(f'<td>{row[k]:,.1f}</td>' for k in ('early_misses','requests_s','p50_us','p95_us','p99_us','evictions'))+'</tr>'
    h+='</table><p>Client policies use 5,000 slots. Native policies share a calibrated byte ceiling. Latencies include client processing, no external origin.</p>'
    (folder/'report.html').write_text(h,encoding='utf8')
    print('Verified 150 complete live runs')
if __name__=='__main__':report(Path('redis-results'))
