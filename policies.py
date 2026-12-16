"""Single-key eviction policies. Request indices are 1-based."""
import heapq
import math
import random
from collections import Counter, OrderedDict

HYBRIDS = ('fixed','monitor','weight','decay','full')
POLICIES = ('random','lru','lfu','arc') + HYBRIDS

class Detector:
    def __init__(self, window=1000, threshold=.60, k=20):
        self.window, self.threshold, self.k = window, threshold, k
        self.counts = Counter()
        self.previous = set()
        self.events = []

    def observe(self, x, t):
        self.counts[x] += 1
        if t % self.window:
            return None
        # Prefer smaller identifiers for frequency ties.
        b = set(heapq.nsmallest(self.k, (i for i,n in self.counts.items() if n>=2),
                                key=lambda i: (-self.counts[i],i)))
        a = self.previous
        eligible = len(a)==len(b)==self.k
        d = 1-len(a & b)/len(a | b) if eligible else None
        alarm = eligible and d >= self.threshold
        self.events.append((t,d,alarm))
        self.previous = b
        self.counts.clear()
        return alarm

class Hybrid:
    def __init__(self, name, cap, seed, window=1000, threshold=.60, sample=16):
        self.name,self.cap,self.window,self.sample = name,cap,window,min(cap,sample)
        self.det = Detector(window,threshold) if name!='fixed' else None
        self.rng = random.Random(seed)
        self.keys = []
        self.data = {}
        self.alpha,self.log = .35,0.
        self.rate = -math.log(2)/window

    def score(self, i, t):
        u,f,l = self.data[i]
        f *= math.exp(self.log-l)
        return self.alpha*math.exp(self.rate*(t-u))+(1-self.alpha)*f/(f+4),u,i

    def select(self,t):
        # Replace the sampled slot in place on insertion.
        return min(self.rng.sample(range(self.cap),self.sample),
                   key=lambda j:self.score(self.keys[j],t))

    def access(self,x,t,write=None):
        old = self.data.get(x)
        hit = old is not None
        if hit:
            _,f,l = old
            f = min(255.,1+f*math.exp(self.log-l))
        else:
            j = self.select(t) if len(self.keys)==self.cap else None
            victim = self.keys[j] if j is not None else None
            if write:
                write(victim,x)  # Only update client metadata after Redis acknowledges.
            if j is None:
                self.keys.append(x)
            else:
                del self.data[victim]
                self.keys[j]=x
            f=1.
        self.data[x]=(t,f,self.log)
        alarm = self.det.observe(x,t) if self.det else None
        if t%self.window==0:
            self.alpha = .85 if alarm and self.name in ('weight','full') else .35
            self.log += math.log(.25 if alarm and self.name in ('decay','full') else .95)
        return hit

class Basic:
    def __init__(self,name,cap,seed):
        self.name,self.cap,self.rng=name,cap,random.Random(seed)
        self.data=OrderedDict()
        self.keys=[]
        self.heap=[]

    def access(self,x,t):
        d=self.data
        hit=x in d
        if self.name=='random':
            if not hit:
                if len(d)==self.cap:
                    j=self.rng.randrange(self.cap)
                    del d[self.keys[j]]
                    self.keys[j]=x
                else:
                    self.keys.append(x)
                d[x]=True
        elif self.name=='lru':
            if hit:
                d.move_to_end(x)
            elif len(d)==self.cap:
                d.popitem(last=False)
            d[x]=True
        else:
            if not hit and len(d)==self.cap:
                while True:
                    f,u,i=heapq.heappop(self.heap)
                    if d.get(i)==(f,u):
                        del d[i]
                        break
            f=d[x][0]+1 if hit else 1
            d[x]=(f,t)
            heapq.heappush(self.heap,(f,t,x))
            if len(self.heap)>3*self.cap:
                self.heap=[(f,u,i) for i,(f,u) in d.items()]
                heapq.heapify(self.heap)
        return hit

class ARC:
    """Megiddo and Modha, FAST 2003, Fig. 4. Oldest list entry first."""
    def __init__(self,c):
        self.c,self.p=c,0.
        self.t1,self.t2,self.b1,self.b2=[OrderedDict() for _ in range(4)]

    def replace(self,x):
        if self.t1 and (len(self.t1)>self.p or
                        (x in self.b2 and len(self.t1)==self.p)):
            self.b1[self.t1.popitem(last=False)[0]]=True
        else:
            self.b2[self.t2.popitem(last=False)[0]]=True

    def access(self,x,t):
        a,b,g,h,c=self.t1,self.t2,self.b1,self.b2,self.c
        if x in a or x in b:
            (a if x in a else b).pop(x)
            b[x]=True
            return True
        if x in g or x in h:
            if x in g:
                self.p=min(c,self.p+max(1,len(h)/len(g)))
            else:
                self.p=max(0,self.p-max(1,len(g)/len(h)))
            self.replace(x)
            (g if x in g else h).pop(x)
            b[x]=True
        else:
            if len(a)+len(g)==c:
                if len(a)<c:
                    g.popitem(last=False)
                    self.replace(x)
                else:
                    a.popitem(last=False)
            elif len(a)+len(b)+len(g)+len(h)>=c:
                if len(a)+len(b)+len(g)+len(h)==2*c:
                    h.popitem(last=False)
                self.replace(x)
            a[x]=True
        return False

def policy(name,cap,seed,**settings):
    if cap<1 or name not in POLICIES:
        raise ValueError((name,cap))
    if name=='arc':
        return ARC(cap)
    if name in HYBRIDS:
        return Hybrid(name,cap,seed,**settings)
    return Basic(name,cap,seed)
