import csv, json, sqlite3, re, hashlib
from pathlib import Path
from openpyxl import Workbook, load_workbook
from contacts import host, rank, emails

fields=['name','website','email','phone','address','city','region','country','category','instagram']
aliases=['business name|business|company|name|title','website|url|site|web|website url','email|primary email|e-mail','phone|telephone|phone number','address|street','city|locality','region|state','country','category|type','instagram|instagram url']
fields.extend(['owner','followers'])
aliases.extend(['owner name|owner|business owner','instagram follower count|followers|follower count|instagram followers'])
aliases[9]+='|instagram page'
def rows(path,sheet='',encoding='auto',sep='auto'):
    path=Path(path)
    if path.suffix.lower()=='.xlsx':
        wb=load_workbook(path,read_only=True,data_only=True)
        try:
            for line in (wb[sheet] if sheet else wb.active).values:
                yield [str(x if x is not None else '').strip() for x in line]
        finally: wb.close()
    else:
        with path.open('rb') as f: sample=f.read(8192)
        if encoding=='auto':
            try: sample.decode('utf-8-sig'); encoding='utf-8-sig'
            except UnicodeError: encoding='cp1252'
        with path.open(encoding=encoding,newline='') as f:
            if sep=='auto':
                try: sep=csv.Sniffer().sniff(f.read(8192),delimiters=',;\t|').delimiter
                except csv.Error: sep=','
                f.seek(0)
            yield from csv.reader(f,delimiter=sep)

def imports(config):
    reader=rows(*config['file'])
    next(reader)
    for n,line in enumerate(reader,2):
        row={k:line[i].strip() for k,i in config['map'].items() if 0<=i<len(line)}
        yield dict(row,source='Import '+Path(config['file'][0]).name+' #'+str(n))

def connect(path):
    db=sqlite3.connect(path,timeout=30)
    db.row_factory=sqlite3.Row
    db.executescript("""
    pragma journal_mode=WAL;
    pragma foreign_keys=ON;
    create table if not exists runs(id integer primary key, started default CURRENT_TIMESTAMP, config text, target integer, state text, note text default '');
    create table if not exists jobs(id integer primary key,run references runs(id), fingerprint text,data text,status text default 'Pending', unique(run,fingerprint));
    create index if not exists pending on jobs(run,status);
    create table if not exists leads(id integer primary key, run references runs(id), business text unique, email text unique, data text, created default CURRENT_TIMESTAMP);
    create index if not exists accepted on leads(run);
    create table if not exists identities(key text primary key,lead references leads(id));
    create table if not exists addresses(email text primary key,lead references leads(id));
    create table if not exists suppressed(email text primary key);
    create table if not exists exports(run,path,created default CURRENT_TIMESTAMP);
    pragma user_version=1;
    """)
    return db

def count(db,r):
    return db.execute('select count(*) from leads where run=?',(r,)).fetchone()[0]

def enqueue(db,r,row):
    data=json.dumps(row,sort_keys=True)
    db.execute('insert or ignore into jobs(run,fingerprint,data) values(?,?,?)',(r,hashlib.sha256(data.encode()).hexdigest(),data))

def norm(v): return re.sub(r'[\W_]','',v.casefold())
def keys(row):
    h=host(row.get('website',''))
    name=norm(row.get('name',''))
    addr=norm(row.get('address',''))
    phone=re.sub(r'\D','',row.get('phone',''))
    res=[]
    if row.get('sid'): res.append(row['sid'])
    if name and addr: res.append('address/'+name+'/'+addr+'/'+norm(row.get('city','')))
    if len(phone)>=7: res.append('phone/'+phone)
    if h and name: res.append('web/'+h+'/'+name)
    if h: res.append('domain/'+h)
    if not res and name: res.append('name/'+name+'/'+norm(row.get('city','')))
    if not res and row.get('instagram'):res.append('ig/'+row['instagram'].lower())
    return res

def accept(db,r,j,row):
    with db:
        db.execute('begin immediate')
        target=db.execute('select target from runs where id=?',(r,)).fetchone()[0]
        if count(db,r)>=target: return
        def finish(status):
            db.execute('update jobs set status=?,data=? where id=?',(status,json.dumps(row),j))
        try: ids=keys(row)
        except ValueError: return finish('Invalid website')
        if not ids: return finish('Missing business')
        for key in ids:
            if db.execute('select 1 from identities where key=?',(key,)).fetchone():
                return finish('Review shared domain' if key.startswith(('domain/','name/')) else 'Duplicate business')
        found=row.get('found',{})
        if row.get('_full'):
            missing=[label for label,ok in [('owner',row.get('owner')),('email',found),('Instagram',row.get('instagram')),('followers',type(row.get('followers'))==int)] if not ok]
            if missing:return finish('Missing '+', '.join(missing))
            if 'ig/'+row['instagram'].lower() not in ids:ids.append('ig/'+row['instagram'].lower())
            if db.execute('select 1 from identities where key=?',(ids[-1],)).fetchone():return finish('Duplicate Instagram')
        if not found: return finish(row.get('reason','No email'))
        eligible=[e for e in found if not db.execute('select 1 from addresses where email=? union all select 1 from suppressed where email=?',(e,e)).fetchone()]
        if not eligible: return finish('Duplicate or suppressed email')
        domain=host(row.get('website',''))
        eligible.sort(key=lambda e:rank(e,domain))
        primary=eligible[0]
        row.update(email=primary,backup=eligible[1:],page=found[primary],selection='Domain match, then inbox priority' if len(eligible)>1 else 'Only eligible address')
        lead=db.execute('insert into leads(run,business,email,data) values(?,?,?,?)',(r,ids[0],primary,json.dumps(row))).lastrowid
        db.executemany('insert into identities values(?,?)',[(k,lead) for k in ids])
        db.executemany('insert into addresses values(?,?)',[(e,lead) for e in eligible])
        finish('Accepted')

def safe(x):
    return "'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x


def run_note(state,note):
    if state=='Target reached':
        return ''
    if 'Network interrupted' in note or 'ConnectionPool' in note or 'ConnectionResetError' in note:
        return note.split(' · ')[0]+' unavailable. Other results are saved. Resume to retry.' if ' · ' in note else 'Connection failed. Resume to retry.'
    return note.replace('quick · ', 'OpenStreetMap · ').replace('overture · ','Overture · ')

def run_totals(db,r,complete):
    from collections import Counter
    groups=Counter()
    for status,total in db.execute('select status,count(*) from jobs where run=? group by status',(r,)):
        if status=='Pending' and complete: status='Not needed'
        elif status.startswith('Missing '):pass
        elif status.startswith(('HTTP ','Robots ','External redirect')): status='Access restricted or redirected'
        elif status.startswith(('Duplicate','Review shared')): status='Duplicates or shared domains'
        elif status not in ('Outside filter','Pending','Accepted','No email','Missing website','Missing business','Invalid website','Not needed'):
            status='Website unavailable'
        groups[status]+=total
    return sorted(groups.items(),key=lambda item:(item[0]!='Accepted',-item[1]))

def export(db,r,path):
    titles=['Business Name','Primary Email','Website','Category','City','Region','Country','Instagram']
    cols='name email website category city region country instagram'.split()
    full=json.loads(db.execute('select config from runs where id=?',(r,)).fetchone()[0]).get('full')
    if full:
        titles=['Owner Name','Email','Business Name','Instagram Page','Instagram Follower Count','Region','City','Country','Website','Category']
        cols='owner email name instagram followers region city country website category'.split()
    excel=str(path).lower().endswith('xlsx')
    suppressed={x[0] for x in db.execute('select email from suppressed')}
    if excel:
        book=Workbook(write_only=True)
        main,back,src,summary=[book.create_sheet(n) for n in ['Leads','Backup Emails','Sources','Run Summary']]
        if full:
            for col,width in zip('ABCDEFGHIJ',[27,42,38,49,30,20,20,20,45,28]):main.column_dimensions[col].width=width
            main.freeze_panes='A2'
        main.append(titles+['ID','Phone','Address','Captured UTC','Reason'])
        back.append(['ID','Backup Email','Source'])
        src.append(['ID','Provider','Primary source','Record ID','Owner source','Followers source','Checked UTC'])
        if full:
            review=book.create_sheet('Incomplete')
            review.freeze_panes='A2'
            for col,width in zip('ABCDEFGHI',[25,42,40,45,32,42,55,45,22]):review.column_dimensions[col].width=width
            review.append(titles[:5]+['Missing fields','Website','Provider','Region'])
            for status,raw in db.execute("select status,data from jobs where run=? and status like 'Missing %'",(r,)):
                item=json.loads(raw)
                item['email']=next((e for e in sorted(item.get('found',{})) if e not in suppressed),'')
                review.append([safe(item.get(k,'')) for k in cols[:5]]+[status,safe(item.get('website','')),safe(item.get('source','')),safe(item.get('region',''))])
        summary.append(['Run',r])
        summary.append(['Target','Accepted','State','Notes'])
        target,state,note=db.execute('select target,state,note from runs where id=?',(r,)).fetchone()
        summary.append([target,count(db,r),state,run_note(state,note)])
        for line in run_totals(db,r,state=='Target reached'): summary.append(list(line))
        summary.append(['© OpenStreetMap contributors • ODbL • https://www.openstreetmap.org/copyright'])
        summary.append(['Overture Maps Places • https://docs.overturemaps.org/guides/places/'])
    else:
        f=open(path,'w',newline='',encoding='utf-8-sig')
        writer=csv.writer(f)
        writer.writerow(titles)
    try:
        for item in db.execute('select * from leads where run=?',(r,)):
            row=json.loads(item['data'])
            if row['email'] in suppressed: continue
            vals=[safe(row.get(k,'')) for k in cols]
            if excel:
                i=item['id']
                main.append(vals+[i,safe(row.get('phone','')),safe(row.get('address','')),item['created'],row['selection']])
                for e in row['backup']:
                    if e not in suppressed: back.append([i,safe(e),safe(row['found'][e])])
                src.append([i,safe(row['source']),safe(row['page']),safe(row.get('sid','')),safe(row.get('owner_source','')),safe(row.get('followers_source','')),row.get('checked','')])
            else: writer.writerow(vals)
        if excel: book.save(path)
    finally:
        if not excel: f.close()
    with db: db.execute('insert into exports(run,path) values(?,?)',(r,str(path)))

