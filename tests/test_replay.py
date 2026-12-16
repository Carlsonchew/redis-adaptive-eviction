import unittest, math, random
from policies import policy, Detector
from simulate import trace
from collections import Counter
from analyze import recovery,boot

class Checks(unittest.TestCase):
    def test_lru_lfu(self):
        for name,expected in [('lru',{2,3}),('lfu',{1,3})]:
            p=policy(name,2,3)
            for t,x in enumerate([1,1,2,3],1): p.access(x,t)
            self.assertEqual(set(p.data),expected)

    def test_arc_ghost_feedback(self):
        p=policy('arc',2,1)
        for t,x in enumerate([1,2,1,3,2],1): p.access(x,t)
        self.assertEqual(p.p,1)
        self.assertEqual(list(p.b2),[1])
        p.access(1,6)
        self.assertEqual(p.p,0)
        self.assertEqual(set(p.t2),{1,2})

    def test_arc_invariants(self):
        r=random.Random(3)
        for c in (1,7,50):
            p=policy('arc',c,1)
            for t in range(5000):
                x=r.randrange(80)
                resident=set(p.t1)|set(p.t2)
                self.assertEqual(p.access(x,t),x in resident)
                keys=[i for d in (p.t1,p.t2,p.b1,p.b2) for i in d]
                self.assertEqual(len(keys),len(set(keys)))
                self.assertLessEqual(len(p.t1)+len(p.t2),c)
                self.assertLessEqual(len(p.t1)+len(p.b1),c)
                self.assertLessEqual(len(keys),2*c)

    def test_eligibility_and_threshold(self):
        for shared,expected in [(11,True),(12,False)]:
            d=Detector(40)
            xs=list(range(20))*2+list(range(20-shared,40-shared))*2+list(range(40))
            for t,x in enumerate(xs,1): d.observe(x,t)
            self.assertEqual(d.events[1][2],expected)
            self.assertEqual(d.events[2],(120,None,False))

    def test_window_timing(self):
        p=policy('full',50,1,window=40)
        for t,x in enumerate(list(range(20))*2+list(range(20,40))*2,1):
            self.assertEqual(p.alpha,.35)
            p.access(x,t)
        self.assertEqual(p.alpha,.85)
        self.assertAlmostEqual(math.exp(p.log),.95*.25)

    def test_eager_vs_lazy(self):
        p=policy('full',60,3,window=80)
        eager={}
        r=random.Random(1)
        for t in range(1,801):
            x=r.randrange(25)+25*((t-1)//80%2)
            eager[x]=min(255,1+eager.get(x,0))
            p.access(x,t)
            if t%80==0:
                for i in eager: eager[i]*=.25 if p.det.events[-1][2] else .95
            for i,(_,f,l) in p.data.items():
                self.assertAlmostEqual(f*math.exp(p.log-l),eager[i])

    def test_policy_capacity(self):
        from policies import POLICIES
        for name in POLICIES:
            p=policy(name,1,11)
            self.assertEqual([p.access(x,t) for t,x in enumerate([4,4,1,4,4],1)],[False,True,False,False,True])

    def test_no_future_leakage(self):
        a,b=trace(1,'abrupt'),trace(1,'stable')
        self.assertEqual(a[:60000],b[:60000])
        self.assertNotEqual(a[60000:],b[60000:])
        for name in ('full','fixed','arc'):
            def replay(xs):
                p=policy(name,100,19)
                return [p.access(x,t) for t,x in enumerate(xs[:60000],1)]
            self.assertEqual(replay(a),replay(b))

    def test_trace_shapes(self):
        a=trace(2,'stable')
        for k in ('burst','scan'):
            b=trace(2,k)
            self.assertEqual(a[65000:],b[65000:])
            if k=='scan':self.assertEqual(len(set(b[60000:65000])),5000)
        self.assertEqual(trace(2,'offset')[:60500],a[:60500])
        self.assertEqual(trace(2,'gradual')[80000:],trace(2,'abrupt')[80000:])

    def test_neutral_monitor(self):
        xs=trace(3,'abrupt')
        a,b=[policy(n,700,3) for n in ('monitor','fixed')]
        for t,x in enumerate(xs,1): self.assertEqual(a.access(x,t),b.access(x,t))
        self.assertEqual(a.keys,b.keys)

    def test_recovery_censoring_and_bootstrap(self):
        self.assertIsNone(recovery([700,900,900],800))
        self.assertEqual(recovery([700,800,800,800],800),4000)
        self.assertEqual(boot([3]*10),(3,3,3))

    def test_failed_write_keeps_metadata(self):
        p=policy('full',1,1)
        p.access(31,1)
        def broken(*args): raise RuntimeError
        with self.assertRaises(RuntimeError): p.access(32,2,broken)
        self.assertEqual(p.keys,[31])
        self.assertEqual(set(p.data),{31})
