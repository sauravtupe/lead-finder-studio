import time,sys,traceback,json,csv,tempfile
from pathlib import Path
from storage import *
from contacts import parse,enrich,get
from engine import Runner

def verify(app,Window,out):
    out.mkdir(exist_ok=True,parents=True)
    log=(out/'report.txt').open('w')
    def ok(s): print(s,file=log,flush=True)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            w=Window(Path(temp))
            w.resize(1150,710);w.show();app.processEvents()
            w.grab().save(str(out/'search.png'))
            ok('PASS desktop launch')
            e,i,l=parse('<a href="mailto:hello@bravo.test">Hi</a><p>sales [at] bravo [dot] test</p><a href="/contact">Contact</a><a href="https://instagram.com/bravo">IG</a>','https://bravo.test')
            assert len(e)==2 and i.endswith('/bravo') and l[0].endswith('contact')
            for s in ['https://127.0.0.1','file:///a','http://[::1]']:
                try:get(s);raise AssertionError('private access allowed')
                except ValueError:pass
            ok('PASS public parsing and blocked local addresses')
            db=w.db
            def run(start,length,target):
                path=Path(temp)/'sample.csv'
                with path.open('w',newline='',encoding='utf8') as f:
                    writer=csv.writer(f);writer.writerow(['Business Name','Email','City','Owner Name','Instagram Page','Instagram Follower Count'])
                    for n in range(start,start+length):writer.writerow([f'Clinic {n}',f'sales@b{n}.test, info@b{n}.test, hello@b{n}.test','Zürich','Alice Smith',f'@biz{n}',n])
                w.file=str(path);w.preview();w.iqty.setValue(target)
                w.importrun()
                while w.active():app.processEvents();time.sleep(.005)
                app.processEvents()
                return w.r
            a=run(0,100,100);assert count(db,a)==100
            b=run(0,125,50);assert count(db,b)==25
            assert json.loads(db.execute("select data from leads where email='info@b0.test'").fetchone()[0])['backup']==['hello@b0.test','sales@b0.test']
            ok('PASS 100 then 125 overlapping rows -> 25 fresh, 25 remaining, 2 backups')
            w.refresh();app.processEvents();w.grab().save(str(out/'runs.png'))
            w.menu.setCurrentRow(3);app.processEvents();w.grab().save(str(out/'leads.png'))
            for ext in ['csv','xlsx']:
                path=Path(temp)/('out.'+ext);export(db,b,path)
                assert len(list(rows(path)))==26
            ok('PASS Excel and CSV round trip')
            from contacts import complete
            import contacts,engine
            fake=contacts.fetch
            def page(u):
                if u.endswith('robots.txt'):return 404,{},b''
                return 200,{'Content-Type':'text/html'},b'<p>Owner: Rachel Parker</p><a href="https://instagram.com/coach_biz">1,250 followers</a><p>hello@coach.test</p>'
            try:
                contacts.fetch=page
                test=complete(dict(source='fixture',website='https://coach.test'))
                assert test['owner']=='Rachel Parker' and test['followers']==1250 and 'hello@coach.test' in test['found'],test
            finally:contacts.fetch=fake
            ok('PASS website owner, email, Instagram link and exact follower parsing')
            from contacts import profile_data,meta_count
            partial={'instagram':'https://www.instagram.com/coach_biz'}
            profile_data(partial,'<h3>Owner</h3><p>Rachel Parker</p><a href="https://instagram.com/coach_biz">1.2K followers</a>','https://coach.test')
            assert partial['owner']=='Rachel Parker' and 'followers' not in partial
            from unittest.mock import patch
            import os
            with patch.dict(os.environ,{'LF_IG_ID':'123','LF_IG_TOKEN':'test'}),patch.object(contacts.requests,'get') as request:
                request.return_value.json.return_value={'business_discovery':{'username':'coach_biz','followers_count':995}}
                meta_count(partial)
                assert partial['followers']==995
            ok('PASS rounded count rejection and simulated Meta response')
            existing=engine.overture
            def fixtures(cfg,*args):
                yield dict(name='West Life Coaching',owner='Isha Shah',email='contact@westco.test',instagram='@westco',followers='120',source='fixture',region=cfg['region'])
                if cfg['region']=='Texas':
                    yield dict(name='Hill Life Coaching',owner='John Stone',email='team@hillco.test',instagram='@hillco',followers='0',source='fixture',region='Texas')
                else:
                    yield dict(name='Test Life Coaching',email='demo@co.test',source='fixture',region=cfg['region'])
            try:
                engine.overture=fixtures
                w.menu.setCurrentRow(0);w.region.setCurrentText('Delaware');w.extra.setText('Texas')
                w.category.setText('Coaches');w.osm.setChecked(False);w.qty.setValue(4);w.start()
                while w.active():app.processEvents();time.sleep(.01)
                assert count(db,w.r)==2
                export(db,w.r,Path(temp)/'review.xlsx')
                report=load_workbook(Path(temp)/'review.xlsx',read_only=True)
                assert len(list(report['Incomplete'].values))==2
                report.close()
                ok('PASS incomplete leads separate from complete export')
                assert db.execute("select count(*) from jobs where run=? and status like 'Missing %'",(w.r,)).fetchone()[0]==1
                ok('PASS two states, rejected incomplete record, duplicate and explicit zero followers')
            finally:engine.overture=existing
            for target in [500,1000,2000]:
                t=time.monotonic()
                c=run(target*10,target+5,target)
                assert count(db,c)==target
                for ext in ['csv','xlsx']:
                    file=Path(temp)/('data.'+ext)
                    export(db,c,file)
                    body=list(rows(file))
                    assert len(body)==target+1 and body[0][:5]==['Owner Name','Email','Business Name','Instagram Page','Instagram Follower Count']
                    assert all(x[0] and x[1] and x[3] and x[4] for x in body[1:])
                ok(f'PASS {target} synthetic complete leads through UI and both exports in {time.monotonic()-t:.2f}s')
            w.close()
    except BaseException:
        traceback.print_exc(file=log)
        log.close()
        sys.exit(1)
    log.close()
