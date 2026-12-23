from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import threading, sqlite3, json, time
from PySide6.QtCore import QThread, Signal
from storage import connect, imports, enqueue, count, accept, keys
from contacts import enrich,complete
from sources import region, osm, overture, quick, prepare, terms, relevant
import queue

class StopRun(Exception): pass
class Runner(QThread):
    update=Signal(str)
    ask=Signal(str)
    def __init__(self,path,runid):
        super().__init__()
        self.path=path
        self.r=runid
        self.paused=self.cancel=False
        self.answer=None
    def check(self):
        while self.paused and not self.cancel: time.sleep(.15)
        if self.cancel: raise StopRun()
    def confirm(self,msg):
        self.answer=None
        self.ask.emit(msg)
        while self.answer is None:
            self.check()
            time.sleep(.1)
        return self.answer
    def run(self):
        db=connect(self.path)
        r=self.r
        cfg=json.loads(db.execute('select config from runs where id=?',(r,)).fetchone()[0])
        target=cfg['target']
        errors=[]
        pool=ThreadPoolExecutor(max_workers=12)
        def state(s):
            with db: db.execute('update runs set state=?,note=? where id=?',(s,'' if s=='Target reached' else ' | '.join(errors),r))
            self.update.emit(s)
        futures={}
        cursor=0
        def work(drain=False):
            nonlocal cursor
            while True:
                self.check()
                if count(db,r)>=target:return True
                batch=db.execute("select id,data from jobs where run=? and status='Pending' and id>? order by id limit ?",(r,cursor,12-len(futures))).fetchall()
                for job in batch:
                    cursor=job['id']
                    row=json.loads(job['data'])
                    if cfg.get('full'):row['_full']=True
                    if 'file' not in cfg and not relevant({**cfg,'region':row.get('region',cfg['region'])},row):
                        with db: db.execute("update jobs set status='Outside filter' where id=?",(cursor,))
                        continue
                    try: known=any(db.execute('select 1 from identities where key=?',(k,)).fetchone() for k in keys(row))
                    except ValueError: known=False
                    if known: accept(db,r,cursor,row)
                    else: futures[pool.submit(complete if cfg.get('full') else enrich,row,self.check)]=(cursor,row)
                if not futures:
                    if batch: continue
                    return False
                blocking=drain or len(futures)==12
                done,_=wait(futures,timeout=.25 if blocking else 0,return_when=FIRST_COMPLETED)
                for f in done:
                    j,row=futures.pop(f)
                    self.check()
                    try: row=f.result()
                    except StopRun: raise
                    except Exception as e:row['reason']=str(e)[:120]
                    accept(db,r,j,row)
                if not blocking:return count(db,r)>=target
        try:
            state('Running')
            with db:
                db.execute("update jobs set status='Pending' where run=? and (status like '%Connection%' or status like '%getaddrinfo%' or status like '%timed out%')",(r,))
                if cfg.get('full'):
                    db.execute("update jobs set status='Pending' where run=? and status like 'Missing %'",(r,))
            if work(): return state('Target reached')
            cache=self.path.parent/'cache'
            cache.mkdir(exist_ok=True)
            if 'file' in cfg: streams=[('Import',lambda:imports(cfg))]
            else:
                streams=[]
                regions=cfg.get('regions') or [cfg['region']]
                for selected in regions:
                    self.check()
                    local=dict(cfg,region=selected)
                    self.update.emit('Resolving '+selected)
                    try:
                        name,poly=region(local,cache)
                        prepare(poly)
                    except Exception as exc:
                        errors.append((selected or cfg['country'])+' boundary unavailable')
                        continue
                    if not (cfg['iso']=='US' and selected and not cfg['city']) and not self.confirm(name+'\nUse this boundary for the search?'):raise StopRun()
                    for fn,enabled in [(quick,cfg['osm']),(overture,cfg['overture']),(osm,cfg.get('bulk'))]:
                        if not enabled:continue
                        def generate(fn=fn,local=local,poly=poly):
                            for row in fn(local,poly,cache,self.check,self.update.emit,self.confirm):
                                if relevant(local,row):yield row
                        streams.append((fn.__name__+' / '+selected,generate))
            messages=queue.Queue(96)
            tasks=queue.Queue()
            def send(event):
                while not self.cancel:
                    try: messages.put(event,timeout=.25);return
                    except queue.Full: pass
                raise StopRun()
            def collect(label,fn):
                try:
                    for row in fn():
                        self.check()
                        send(('row',row))
                except StopRun: return
                except Exception as exc:
                    if self.cancel:return
                    raw=str(exc)
                    why='Network interrupted.' if any(k in raw.lower() for k in ('timeout','timed out','connection','resolve','http error')) else raw[:150]
                    send(('error',label+' · '+why))
                if not self.cancel: send(('done',label))
            active=set()
            for label,fn in streams:
                label={'quick':'OpenStreetMap','overture':'Overture','osm':'Regional file'}.get(label,label)
                active.add(label)
                tasks.put((label,fn))
            def consume():
                while not self.cancel:
                    try: job=tasks.get_nowait()
                    except queue.Empty:return
                    try:collect(*job)
                    except StopRun:return
            for _ in range(min(1 if cfg.get('bulk') else 2,len(streams))):
                threading.Thread(target=consume,daemon=True).start()
            pending=0
            started=time.monotonic()
            last=started
            while active:
                self.check()
                try: kind,value=messages.get(timeout=.4)
                except queue.Empty: kind,value='idle',None
                if kind=='row':
                    enqueue(db,r,value)
                    pending+=1
                elif kind=='error':
                    errors.append(value)
                    self.update.emit(value+'  ·  Checking remaining sources')
                elif kind=='done': active.discard(value)
                if pending>=24 or kind!='row':
                    db.commit()
                    pending=0
                    if work(): return state('Target reached')
                now=time.monotonic()
                if now-last>5 and active:
                    self.update.emit('Searching '+', '.join(sorted(active))+'  ·  '+str(int(now-started))+'s elapsed')
                    last=now
            if work(True): return state('Target reached')
            if not errors and count(db,r) and cfg.get('full'):return state('Sources exhausted')
            if errors and count(db,r):
                return state('Partial results')
            if not errors and not count(db,r):
                errors.append('No complete leads. Export Excel to review missing fields or add more states.' if cfg.get('full') else 'No fresh contacts. Try another category.')
            state('Source error' if errors and not errors[0].startswith(('No fresh','No complete')) else 'Sources exhausted')
        except StopRun: state('Stopped')
        except Exception as e:
            db.rollback()
            errors.append(str(e)[:500])
            state('Failed')
        finally:
            self.cancel=True
            pool.shutdown(wait=False,cancel_futures=True)
            db.close()

