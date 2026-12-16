"""Protocol and controller tests only. No assumption that Redis is installed."""
import unittest
from io import BytesIO
from live import encode, read, key, value
from policies import policy

class Protocol(unittest.TestCase):
    def test_binary_payload(self):
        self.assertEqual(len(value(77)),256)
        self.assertEqual(encode('GET',key(19)),b'*2\r\n$3\r\nGET\r\n$10\r\nexp:000019\r\n')
        self.assertEqual(read(BytesIO(b'$256\r\n'+value(7)+b'\r\n')),value(7))

    def test_replies(self):
        self.assertEqual(read(BytesIO(b'*3\r\n+OK\r\n:12\r\n$-1\r\n')),[b'OK',12,None])
        with self.assertRaises(IOError):read(BytesIO(b'$5\r\nab'))
        with self.assertRaises(RuntimeError):read(BytesIO(b'-ERR bad command\r\n'))

    def test_client_write_order(self):
        store={}
        def write(v,x):
            if v is not None:del store[v]
            store[x]=value(x)
        p=policy('full',18,3)
        for t in range(1,8000):
            x=(t*t)%151
            self.assertEqual(x in store,p.access(x,t,write))
            self.assertEqual(set(p.data),set(store))
