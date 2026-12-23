import tempfile
from main import QApplication,Window,Path
from storage import export,load_workbook
app=QApplication([])
with tempfile.TemporaryDirectory() as temp:
    w=Window(Path(temp))
    db=w.db
    with db:
        db.execute("insert into runs(id,config,target,state,note) values(4,'{}',1,'Target reached','quick Network interrupted. Resume to retry.')")
        db.execute("""insert into leads(run,business,email,data) values(4,'demo','hi@demo.test','{"email":"hi@demo.test","page":"fixture","backup":[],"selection":"fixture","source":"fixture"}')""")
        for i,s in enumerate(['Accepted','HTTPSConnectionPool(host=abc)','(<HTTPSConnection(host=xyz)','[SSL: CERTIFICATE_VERIFY_FAILED]']):
            db.execute('insert into jobs(run,fingerprint,data,status) values(4,?,?,?)',(str(i),'{}',s))
    w.r=4
    w.refresh()
    print(w.message.text(),w.stats.text())
    assert 'retry' not in w.message.text() and 'Legacy email run' in w.stats.text()
    file=Path(temp)/'out.xlsx'
    export(db,4,file)
    book=load_workbook(file)
    result=str(list(book['Run Summary'].values))
    assert 'retry' not in result and 'Connection' not in result and 'Website unavailable' in result
    book.close()
    w.close()

