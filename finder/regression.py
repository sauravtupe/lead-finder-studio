import tempfile,json
from pathlib import Path
from PySide6.QtCore import QCoreApplication
import engine
from storage import connect,count
from sources import terms,region
app=QCoreApplication([])
assert "dentist" in terms("Dentisit")
assert "financial coach" in terms("Finance coaches")
assert "financial advisor" not in terms("Finance coaches")
def offline(*args):raise ConnectionResetError("Connection reset")
def ok(*args):
    yield dict(name="Local Financial Coaching and Dentistry",email="info@fresh.test",source="fixture")
with tempfile.TemporaryDirectory() as folder:
    dbpath=Path(folder)/"test.db"
    db=connect(dbpath)
    for state,category in [("California","Finance coaches"),("Washington","Dentisit")]:
        c=dict(country="United States",region=state,city="",category=category,iso="US",target=100,osm=True,overture=True)
        assert region(c,Path(folder))[1].is_valid
        with db:
            rid=db.execute("insert into runs(config,target,state) values(?,100,'Queued')",(json.dumps(c),)).lastrowid
        engine.quick=offline
        engine.overture=ok
        t=engine.Runner(dbpath,rid)
        t.confirm=lambda msg:True
        t.run()
        assert count(db,rid)==(1 if rid==1 else 0)
        print(state,db.execute("select state,note from runs where id=?",(rid,)).fetchone()[:])
    db.close()
