import tempfile,time,json,csv
from pathlib import Path
from storage import *
from engine import Runner
from PySide6.QtCore import QCoreApplication
app=QCoreApplication([])
with tempfile.TemporaryDirectory() as root:
    p=Path(root)/'data.db'
    db=connect(p)
    def start(c):
        with db:
            return db.execute("insert into runs(config,target,state) values(?,?,'Queued')",(json.dumps(c),c['target'])).lastrowid
    c={'file':['sample.xlsx','','auto','auto'],'map':dict(name=0,website=1,email=2,city=3),'target':3}
    r=start(c)
    t=Runner(p,r);t.paused=True;t.start();time.sleep(.3)
    assert not count(db,r)
    t.cancel=True;t.wait()
    assert db.execute('select state from runs').fetchone()[0]=='Stopped'
    db.close();db=connect(p)
    t=Runner(p,r);t.start();t.wait()
    assert count(db,r)==2
    print('PASS XLSX pause, stop, reopen and resume')
    with db:db.execute("insert into suppressed values('info@sampledental.test')")
    output=Path(root)/'filtered.csv'
    export(db,r,output)
    assert len(list(rows(output)))==2
    print('PASS suppression')
    c['file'][0]='sample.csv'
    t=Runner(p,start(c));t.start();t.wait()
    assert db.execute('select count(*) from leads').fetchone()[0]==2
    print('PASS repeat CSV skipped after Excel')
    db.close()
