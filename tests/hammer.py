"""Type into N terminals while they echo and print. Exits 0 if every byte round-trips."""
import os,sys,threading,time
sys.path.insert(0,sys.argv[1]); os.environ['POCKETOS_HOME']='/tmp/hm'; os.makedirs('/tmp/hm',exist_ok=True)
import pocketd
from pocketd import term
secs=float(sys.argv[2]); stop=time.monotonic()+secs; n=[0]; bad=[]
def one(k):
    c=0
    while time.monotonic()<stop:
        t=term.Term('/tmp',80,24); pos=0
        t.write(b'cat\n')
        while not t.busy(): time.sleep(.05)
        time.sleep(.3); pos=t.end
        for i in range(40):
            tag=b'k%d-%d-%d|'%(k,c,i)
            for ch in tag: t.write(bytes([ch]))
            t.write(b'\n'); end=time.monotonic()+20; seen=b''
            while seen.count(tag)<2:
                at,d,x=t.read(pos,1); pos=at+len(d); seen+=d; assert b'\0' not in d; t.foreground()
                if time.monotonic()>end: bad.append((tag,seen[-200:])); return
            n[0]+=1
        t.resize(90,30); t.close(); c+=1
ts=[threading.Thread(target=one,args=(k,)) for k in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
term.close_all()
print('lines echoed',n[0],'bad',bad[:2],flush=True); os._exit(bool(bad))
