"""Private disposable Redis instances on Linux. Never targets an existing database."""
from pathlib import Path
import argparse, hashlib, json, math, os, platform, random, secrets, shutil
import socket, subprocess, sys, tempfile, time, traceback
from contextlib import contextmanager
from simulate import trace, digest, WARM, SEEDS
from analyze import save
from policies import policy

NATIVE=('allkeys-lru','allkeys-lfu')
MODES=('fixed','monitor','full')+NATIVE

def encode(*args):
    parts=[a if isinstance(a,bytes) else str(a).encode() for a in args]
    return b'*%d\r\n'%len(parts)+b''.join(b'$%d\r\n'%len(x)+x+b'\r\n' for x in parts)

def read(f):
    line=f.readline()
    if not line.endswith(b'\r\n'): raise IOError('incomplete reply')
    typ,v=line[:1],line[1:-2]
    if typ==b'+': return v
    if typ==b'-': raise RuntimeError(v.decode())
    if typ==b':': return int(v)
    if typ==b'$':
        n=int(v)
        if n==-1:return None
        b=f.read(n+2)
        if len(b)!=n+2 or b[-2:]!=b'\r\n': raise IOError('truncated bulk')
        return b[:-2]
    if typ==b'*': return [read(f) for _ in range(int(v))]
    raise ValueError(typ)

class Connection:
    def __init__(self,path):
        self.s=socket.socket(socket.AF_UNIX)
        self.s.settimeout(30)
        self.s.connect(str(path))
        self.f=self.s.makefile('rb')
    def __call__(self,*a):
        self.s.sendall(encode(*a))
        return read(self.f)
    def close(self):
        self.f.close()
        self.s.close()

@contextmanager
def server():
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'db.sock'
        proc=subprocess.Popen(['redis-server','--port','0','--unixsocket',str(path),
            '--unixsocketperm','700','--dir',folder,'--appendonly','no','--save','',
            '--maxmemory-policy','noeviction','--maxmemory','128mb','--loglevel','warning'],
            stdout=subprocess.DEVNULL)
        admin=client=None
        try:
            for _ in range(300):
                if proc.poll()!=None: raise RuntimeError('server startup failed')
                if path.exists():break
                time.sleep(.02)
            admin=Connection(path)
            token=secrets.token_hex(20)
            admin('ACL','SETUSER','trial','reset','on','>'+token,'~exp:*','+get','+set','+del')
            client=Connection(path)
            if client('AUTH','trial',token)!=b'OK':raise RuntimeError('auth')
            yield admin,client
        finally:
            for conn in (admin,client):
                if conn:conn.close()
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)

def info(a):
    raw=dict(line.split(':',1) for line in a('INFO').decode().splitlines() if ':' in line)
    return {k:raw[k] for k in ('redis_version','evicted_keys','used_memory','used_memory_rss',
          'keyspace_hits','keyspace_misses','used_cpu_sys','used_cpu_user')}

def key(x): return ('exp:%06d'%x).encode()
def value(x): return x.to_bytes(4,'big')*64

def calibrate():
    with server() as (a,db):
        for _ in range(2):info(a)
        baseline=int(info(a)['used_memory'])
        for i in range(5000): db('SET',key(i),value(i))
        ceiling=int(info(a)['used_memory'])
        return baseline,ceiling

def rss():
    return int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')

def measure(a,db,mode,xs,seed,ceiling,warm=WARM):
    native=mode in NATIVE
    if native:
        a('CONFIG','SET','maxmemory-policy',mode)
        a('CONFIG','SET','maxmemory',ceiling)
    config={s:a('CONFIG','GET',s)[1].decode() for s in ('maxmemory','maxmemory-policy',
        'maxmemory-samples','lfu-log-factor','lfu-decay-time','appendonly','save')}
    p=None if native else policy(mode,5000,seed+1000000)
    def write(victim,x):
        if victim!=None and db('DEL',key(victim))!=1: raise RuntimeError('absent victim')
        if db('SET',key(x),value(x))!=b'OK': raise RuntimeError('insert failed')
    hits=bytearray()
    ns=[]
    for t,x in enumerate(xs,1):
        if t==warm+1:
            before=info(a)
            cpu=time.process_time()
            start=time.perf_counter()
        begin=time.perf_counter_ns()
        result=db('GET',key(x))
        hit=result is not None
        if hit and result!=value(x):raise RuntimeError(f'incorrect payload at {t}')
        if native:
            if not hit:write(None,x)
        else:
            if hit!=(x in p.data):raise RuntimeError(f'metadata mismatch at {t}')
            p.access(x,t,write)
        end=time.perf_counter_ns()
        if t>warm:
            ns.append(end-begin)
            hits.append(hit)
    seconds=time.perf_counter()-start
    client_cpu=time.process_time()-cpu
    after=info(a)
    mem=rss()
    def change(s):return int(after[s])-int(before[s])
    if change('keyspace_hits')!=sum(hits) or change('keyspace_misses')!=len(hits)-sum(hits):
        raise RuntimeError('server/client counters disagree')
    if native and change('evicted_keys')==0: raise RuntimeError('no memory pressure')
    if not native and int(after['evicted_keys']): raise RuntimeError('unplanned eviction')
    if not native and set(a('KEYS','exp:*'))!={key(x) for x in p.data}:raise RuntimeError('resident state')
    times=sorted(ns)
    def quantile(q):return times[math.ceil(q*len(ns))-1]/1000
    boundary=ns[999::1000]
    return dict(mode=mode,seed=seed,trace=digest(xs),config=config,before=before,after=after,
        resident=a('DBSIZE'),measured=len(hits),hits=sum(hits),evictions=change('evicted_keys'),
        requests_s=len(hits)/seconds,seconds=seconds,client_cpu_s=client_cpu,client_rss=mem,
        server_cpu_s=sum(float(after[s])-float(before[s]) for s in ('used_cpu_sys','used_cpu_user')),
        server_used=int(after['used_memory']),p50_us=quantile(.50),p95_us=quantile(.95),
        p99_us=quantile(.99),boundary_mean_us=sum(boundary)/len(boundary)/1000,
        post_miss=10000-sum(hits[40000:50000]),hit_blocks=[sum(hits[j:j+1000]) for j in range(0,len(hits),1000)])

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--smoke',action='store_true')
    args=ap.parse_args()
    if not sys.platform.startswith('linux') or not shutil.which('redis-server'):
        sys.exit('LIVE NOT RUN: Linux with redis-server 7+ required. See README.')
    folder=Path('redis-smoke' if args.smoke else 'redis-results')
    folder.mkdir(exist_ok=False)
    baseline,limit=calibrate()
    print('Dedicated Redis | unix socket | empty bytes',baseline,'native ceiling',limit,flush=True)
    meta=dict(os=platform.platform(),python=sys.version,processor=platform.processor(),
              memory=Path('/proc/meminfo').read_text().splitlines()[0],empty=baseline,limit=limit,
              redis=subprocess.check_output(['redis-server','--version'],text=True),client='stdlib RESP2')
    (folder/'environment.json').write_text(json.dumps(meta,indent=2))
    records=[]
    for seed in ([1] if args.smoke else SEEDS):
        order=[(k,m) for k in (['abrupt'] if args.smoke else ['stable','abrupt','scan']) for m in MODES]
        random.Random(2102+seed).shuffle(order)
        for k,m in order:
            xs=trace(seed,k)
            try:
                with server() as (a,db): row=measure(a,db,m,xs,seed,limit)
                row['kind']=k
                if not args.smoke and m not in NATIVE:
                    raw=json.loads(Path(f'results/raw/{k}-{seed}.json').read_text())
                    expected=next(z for z in raw['runs'] if z['policy']==m and z['capacity']==5000
                                  and z['window']==1000 and z['sample']==16 and z['threshold']==.60)
                    if row['hit_blocks']!=expected['hits'] or raw['trace']!=row['trace']:
                        raise RuntimeError('live vs replay mismatch')
                (folder/f'{seed}-{k}-{m}.json').write_text(json.dumps(row,indent=2))
                records.append({j:v for j,v in row.items() if not isinstance(v,(list,dict))})
                print(k,seed,m,'hits',row['hits'],'p99 us',row['p99_us'],'requests/s',round(row['requests_s']),flush=True)
            except Exception:
                (folder/f'FAILED-{seed}-{k}-{m}.txt').write_text(traceback.format_exc())
                raise
    save('live',records,folder)
    print('LIVE COMPLETE',len(records))
if __name__=='__main__':main()
