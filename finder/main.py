import sys, os, shutil, sqlite3, json, re, traceback
from pathlib import Path
import ctypes
if sys.platform=='win32':
    ctypes.WinDLL(str(Path(os.environ['SystemRoot'])/'System32'/'icuuc.dll'))
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QTimer,QLockFile
from PySide6.QtGui import QFont
import pycountry
from storage import connect, rows, aliases, fields, export, count, load_workbook, emails
from engine import Runner
from sources import terms

ROOT=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/'LeadFinder'
style="""
* {font:10pt "Segoe UI";color:#eef1f6}
QMainWindow,QStackedWidget,QScrollArea,QScrollArea>QWidget>QWidget {background:#11151c;border:none}
QFrame#mast {background:#090c11;border-bottom:1px solid #303640}
QListWidget {background:transparent;border:none;outline:none}
QListWidget::item {color:#abb4c1;padding:10px 14px;border-radius:8px;margin:4px}
QListWidget::item:selected {background:#303437;color:#ffdb92}
QListWidget::item:hover {background:#252b35}
QLabel#brand {color:#faD48a;font:700 16pt "Segoe UI"}
QLabel#title {font:600 23pt "Segoe UI"}
QLabel#sub {color:#abb7c8}
QLabel#eyebrow {color:#eac57c;font:600 9pt "Segoe UI";letter-spacing:1px}
QLabel#metric {font:600 16pt "Segoe UI"}
QFrame#panel {background:#1a202b;border:1px solid #303949;border-radius:14px}
QLineEdit,QComboBox,QSpinBox,QTextEdit,QTableWidget {background:#171d27;border:1px solid #364050;border-radius:8px;padding:9px;selection-background-color:#404e60;selection-color:white}
QComboBox QAbstractItemView {background:#202733;selection-background-color:#445269}
QPushButton {background:#222b37;border:1px solid #3d495a;border-radius:8px;padding:11px 18px;font-weight:600}
QPushButton:hover {background:#354150}
QPushButton#primary {background:#f5ce85;color:#171510;border:none}
QPushButton#primary:hover {background:#ffe4ad}
QPushButton:disabled {color:#798190;background:#191f28;border-color:#2d3440}
QLineEdit:focus,QComboBox:focus,QPushButton:focus,QSpinBox:focus {border:1px solid #efc376}
QHeaderView::section {background:#202834;color:#bfc8d4;padding:10px;border:none;font-weight:600}
QTableWidget::item {padding-left:8px;border-bottom:1px solid #262e3a}
QTableWidget::item:selected {background:#364459;color:white}
QProgressBar {background:#333d4b;border:0;border-radius:4px;max-height:8px;min-height:8px}
QProgressBar::chunk {background:#f3c878;border-radius:4px}
QCheckBox {spacing:8px;padding:6px}
QCheckBox::indicator {width:16px;height:16px}
QToolTip {background:#222b37;color:white}
QMessageBox,QDialog {background:#171d27}
"""
from PySide6.QtGui import QPainter,QPen,QColor,QPalette
class Gauge(QWidget):
    def __init__(self):
        super().__init__()
        self.value=0
        self.setFixedSize(120,120)
    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for color,span in [('#343e4e',1),('#f6cf87',self.value)]:
            p.setPen(QPen(QColor(color),8,Qt.SolidLine,Qt.RoundCap))
            p.drawArc(9,9,102,102,1440,-round(5760*span))
        p.setPen(QColor('#ffffff'))
        p.setFont(QFont('Segoe UI',16,600))
        p.drawText(self.rect(),Qt.AlignCenter,f'{self.value:.0%}')
        p.end()
def panel(parent):
    box=QFrame();box.setObjectName('panel');parent.addWidget(box)
    inner=QVBoxLayout(box);inner.setContentsMargins(22,18,22,18);inner.setSpacing(12)
    return inner
def label(t,name=''):
    a=QLabel(t);a.setObjectName(name);a.setWordWrap(True);a.setTextFormat(Qt.PlainText);return a
def btn(t,fn,primary=False):
    a=QPushButton(t);a.clicked.connect(lambda:fn())
    if primary:a.setObjectName('primary')
    return a
def line(t=''):
    a=QLineEdit();a.setPlaceholderText(t);return a
def combo(items):
    a=QComboBox();a.addItems(items);return a
def bar(layout,*w):
    l=QHBoxLayout();l.setSpacing(10)
    for x in w:
        if x is None:l.addStretch()
        else:l.addWidget(x)
    layout.addLayout(l)
def grid(headers):
    t=QTableWidget(0,len(headers));t.setHorizontalHeaderLabels(headers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows);t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers);t.verticalHeader().hide();t.setShowGrid(False)
    t.horizontalHeader().setStretchLastSection(True);t.verticalHeader().setDefaultSectionSize(36)
    t.setMinimumHeight(155)
    return t
def fill(t,data):
    t.setSortingEnabled(False);t.setRowCount(0)
    for i,row in enumerate(data):
        t.insertRow(i)
        for j,x in enumerate(row):
            item=QTableWidgetItem(str(x));item.setToolTip(str(x));t.setItem(i,j,item)
    t.resizeColumnsToContents()
    for j in range(t.columnCount()):t.setColumnWidth(j,min(340,t.columnWidth(j)))
    t.setSortingEnabled(True)

class Window(QMainWindow):
    def __init__(self,root=ROOT):
        super().__init__()
        root.mkdir(parents=True,exist_ok=True)
        self.path=root/'contacts.db'
        self.lock=QLockFile(str(root/'app.lock'))
        if not self.lock.tryLock(100):raise RuntimeError('Lead Finder is already open')
        self.db=connect(self.path)
        with self.db:self.db.execute("update runs set state='Interrupted' where state='Running'")
        self.r=self.db.execute('select max(id) from runs').fetchone()[0]
        self.runner=None;self.offset=0
        self.setWindowTitle('Lead Finder  /  Studio 2.2');self.resize(1210,810)
        base=QWidget();self.setCentralWidget(base)
        outer=QVBoxLayout(base);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
        head=QFrame();head.setFixedHeight(72);head.setObjectName('mast');outer.addWidget(head)
        nav=QHBoxLayout(head);nav.setContentsMargins(32,9,30,9)
        nav.addWidget(label('Lead Finder','brand'));nav.addSpacing(30)
        self.menu=QListWidget();self.menu.setFlow(QListView.LeftToRight);self.menu.setFixedHeight(50)
        self.menu.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav.addWidget(self.menu,1);nav.addWidget(label('LOCAL   /   2.2','eyebrow'))
        self.stack=QStackedWidget();outer.addWidget(self.stack)
        for title,subtitle,fn in [
            ('New search','Find public business contacts in a specific market.',self.search),
            ('Import','Map a CSV or Excel file to your local workspace.',self.imports),
            ('Runs','Track collection and export accepted contacts.',self.runs),
            ('Leads','Browse primary emails, backups and sources.',self.leads),
            ('Settings','Manage your local data and exclusions.',self.settings)]:
            self.menu.addItem(title)
            scroll=QScrollArea();scroll.setWidgetResizable(True);self.stack.addWidget(scroll)
            page=QWidget();scroll.setWidget(page)
            l=QVBoxLayout(page);l.setContentsMargins(34,28,34,26);l.setSpacing(12)
            caption=label(subtitle,'sub');caption.setMinimumWidth(340);caption.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
            bar(l,label({'New search':'Find businesses','Runs':'Search activity','Leads':'Contact library'}.get(title,title),'title'),None,caption)
            fn(l)
        self.menu.currentRowChanged.connect(self.switch);self.menu.setCurrentRow(0)
        self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(1200)
        self.history();self.refresh()
    def switch(self,i):
        self.stack.setCurrentIndex(i)
        if i==2:self.history();self.refresh()
        if i==3:self.showleads()
    def alert(self,text): QMessageBox.warning(self,'Lead Finder',str(text))
    def question(self,text):return QMessageBox.question(self,'Lead Finder',text)==QMessageBox.Yes
    def active(self):return self.runner is not None and self.runner.isRunning()
    def target(self):
        t=QSpinBox();t.setRange(1,2147483647);t.setValue(100);t.setGroupSeparatorShown(True);return t
    def search(self,l):
        self.countries={x.name:x.alpha_2 for x in pycountry.countries}
        self.country=combo(sorted(self.countries));self.country.setCurrentText('United States')
        self.region=combo([]);self.region.setEditable(True);self.city=line('Optional city')
        self.category=line('e.g. Dentist, dental clinic');self.qty=self.target()
        def regions():
            self.region.clear();self.region.addItem('')
            self.region.addItems(sorted(x.name for x in pycountry.subdivisions.get(country_code=self.countries[self.country.currentText()]) or []))
        self.country.currentTextChanged.connect(regions);regions()
        page=l
        l=panel(page)
        l.addWidget(label('01    MARKET & AUDIENCE','eyebrow'))
        g=QGridLayout();l.addLayout(g);g.setSpacing(12)
        for i,(t,w) in enumerate([('Country',self.country),('State or region',self.region),('City',self.city),('Business category',self.category),('Complete leads',self.qty)]):
            col=i%3 if i<3 else (0 if i==3 else 2)
            row=0 if i<3 else 2
            g.addWidget(label(t,'sub'),row,col);g.addWidget(w,row+1,col,1,2 if i==3 else 1)
            g.setColumnStretch(col,1)
        self.extra=line('Additional states, separated by commas (optional)')
        l.addWidget(self.extra)
        self.hint=label('Separate related categories with commas.','sub');l.addWidget(self.hint)
        self.category.textChanged.connect(lambda s:self.hint.setText('Matching terms  ·  '+', '.join(terms(s))))
        self.ov=QCheckBox('Overture Places');self.osm=QCheckBox('OpenStreetMap')
        self.ov.setChecked(True);self.osm.setChecked(True)
        self.bulk=QCheckBox('Large offline map download (optional)')
        l=panel(page);l.addWidget(label('02    DISCOVERY SOURCES','eyebrow'))
        bar(l,self.ov,self.osm,self.bulk,None)
        l.addWidget(label('Required: owner name, email, Instagram page and exact followers. Business name is optional. Missing data reduces yield. Set up Meta in Settings for more coverage.','sub'))
        l=page
        bar(l,btn('Start search',self.start,True),btn('Import a file',lambda:self.menu.setCurrentRow(1)),None)
        l.addStretch()
        l.addWidget(label('© OpenStreetMap contributors  /  Geofabrik  ·  Overture Maps Places','sub'))
    def start(self):
        c=dict(country=self.country.currentText(),region=self.region.currentText().strip(),city=self.city.text().strip(),category=self.category.text().strip(),bulk=self.bulk.isChecked(),overture=self.ov.isChecked(),osm=self.osm.isChecked(),target=self.qty.value())
        c['iso']=self.countries[c['country']]
        if self.extra.text().strip():
            if c['city'] or c['bulk']:return self.alert('Clear city and offline download for multi-state searches.')
            lookup={self.region.itemText(i).casefold():self.region.itemText(i) for i in range(self.region.count())}
            names=[v.strip().casefold() for v in [c['region']]+self.extra.text().split(',') if v.strip()]
            if not names or any(v not in lookup for v in names):return self.alert('Use the full region names from the dropdown.')
            c['regions']=list(dict.fromkeys(lookup[v] for v in names))
            c['region']=', '.join(c['regions'])
        if not terms(c['category']) or not(c['osm'] or c['overture'] or c['bulk']):return self.alert('Enter a category and choose a source.')
        self.create(c)
    def imports(self,l):
        self.file='';self.filename=label('No file selected')
        bar(l,btn('Choose file',self.choose),self.filename,None)
        self.sheet=combo([]);self.enc=combo(['auto','utf-8-sig','cp1252','utf-16']);self.sep=combo(['auto',',',';','Tab','|'])
        bar(l,label('Sheet'),self.sheet,label('Encoding'),self.enc,label('Separator'),self.sep,btn('Preview',self.preview))
        self.previewgrid=grid(['Preview']);l.addWidget(self.previewgrid)
        g=QGridLayout();l.addLayout(g);self.maps={}
        for i,k in enumerate(fields):
            a=combo([]);a.setMinimumContentsLength(10);a.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.maps[k]=a;g.addWidget(label(k.title()),i//2,i%2*2);g.addWidget(a,i//2,i%2*2+1)
        self.iqty=self.target()
        bar(l,label('Complete leads'),self.iqty,None,btn('Start import',self.importrun,True))
        self.loaded=None
    def choose(self):
        f=QFileDialog.getOpenFileName(self,'Open list','','Lists (*.csv *.xlsx)')[0]
        if not f:return
        self.file=f;self.filename.setText(Path(f).name);self.sheet.clear()
        if f.lower().endswith('.xlsx'):
            book=load_workbook(f,read_only=True);self.sheet.addItems(book.sheetnames);book.close()
        self.preview()
    def opts(self):return [self.file,self.sheet.currentText(),self.enc.currentText(),self.sep.currentText().replace('Tab','\t')]
    def preview(self):
        from itertools import islice
        self.loaded=None
        if not self.file:return self.alert('Select a file first.')
        it=rows(*self.opts());headers=next(it,[])
        if not headers:return self.alert('Empty file.')
        self.previewgrid.setColumnCount(len(headers));self.previewgrid.setHorizontalHeaderLabels(headers)
        fill(self.previewgrid,islice(it,5))
        for a,pattern in zip(self.maps.values(),aliases):
            a.clear();a.addItems(['Skip']+headers)
            a.setCurrentIndex(next((i+1 for i,h in enumerate(headers) if h.strip().lower() in pattern.split('|')),0))
        self.loaded=self.opts()
    def importrun(self):
        if self.loaded!=self.opts():return self.alert('Preview the file first.')
        m={k:a.currentIndex()-1 for k,a in self.maps.items()}
        if max(m['website'],m['email'])<0:return self.alert('Map a website or email column.')
        self.create({'file':self.loaded,'map':m,'target':self.iqty.value()})
    def create(self,c):
        c['full']=True
        if self.active():return self.alert('Finish the active run first.')
        with self.db:self.r=self.db.execute("insert into runs(config,target,state) values(?,?,'Queued')",(json.dumps(c),c['target'])).lastrowid
        self.launch()
    def launch(self):
        if not self.r or self.active():return
        old=json.loads(self.db.execute('select config from runs where id=?',(self.r,)).fetchone()[0])
        if not old.get('full'):
            return self.alert('This is an email-only run. Start a new search for complete leads. Previous contacts remain in history.')
        self.runner=Runner(self.path,self.r)
        self.runner.update.connect(self.message.setText)
        self.runner.ask.connect(self.answer)
        self.runner.finished.connect(self.history)
        self.pause.setText('Pause')
        self.runner.start();self.menu.setCurrentRow(2);self.history()
    def answer(self,msg):self.runner.answer=self.question(msg)
    def toggle(self):
        if self.active():
            self.runner.paused=not self.runner.paused
            self.pause.setText('Resume' if self.runner.paused else 'Pause')
        else:self.launch()
    def stop(self):
        if self.active():self.runner.cancel=True;self.message.setText('Stopping after current request…')
    def runs(self,l):
        top=panel(l)
        line1=QHBoxLayout();top.addLayout(line1);line1.setSpacing(24)
        self.gauge=Gauge();line1.addWidget(self.gauge)
        details=QVBoxLayout();line1.addLayout(details,1);details.setSpacing(8)
        self.context=label('COLLECTION','eyebrow');details.addWidget(self.context)
        self.runMetric=label('No searches yet','metric');details.addWidget(self.runMetric)
        self.progress=QProgressBar();self.progress.setTextVisible(False);details.addWidget(self.progress)
        self.message=label('Start a search or import a file.','sub');details.addWidget(self.message)
        self.stats=label('');top.addWidget(self.stats)
        self.pause=btn('Resume',self.toggle);self.stopbtn=btn('Stop',self.stop)
        bar(l,label('RUN HISTORY','eyebrow'),None,self.pause,self.stopbtn,btn('Export CSV',lambda:self.save('csv')),btn('Export Excel',lambda:self.save('xlsx'),True))
        self.hist=grid(['Run','Started UTC','Search','Target','Status']);l.addWidget(self.hist)
        self.hist.cellClicked.connect(self.selectrun);self.hist.verticalHeader().hide()
        self.hist.verticalHeader().setDefaultSectionSize(43)
        self.hist.horizontalHeader().setStretchLastSection(False);self.hist.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        l.addWidget(label('CSV contains complete leads. Excel also includes a separate Incomplete sheet for new runs.','sub'))
    def selectrun(self,i,j):
        if self.active():
            self.history();return
        self.r=int(self.hist.item(i,0).text());self.refresh()
    def history(self):
        data=[]
        for x in self.db.execute('select * from runs order by id desc'):
            c=json.loads(x['config'])
            data.append([x['id'],x['started'],Path(c['file'][0]).name if 'file'in c else c['category']+' / '+(c['city'] or c['region'] or c['country']),x['target'],x['state']])
        fill(self.hist,data);self.hist.setSortingEnabled(False)
        self.hist.setColumnWidth(4,175);self.hist.setColumnWidth(1,185)
        for i in range(self.hist.rowCount()):
            if int(self.hist.item(i,0).text())==self.r:self.hist.selectRow(i)
        self.refresh()
    def refresh(self):
        self.stopbtn.setEnabled(self.active())
        if not self.r:self.pause.setEnabled(False);return
        r=self.db.execute('select * from runs where id=?',(self.r,)).fetchone()
        if not r:return
        n=count(self.db,self.r);t=r['target']
        c=json.loads(r['config'])
        self.context.setText('RUN '+str(self.r)+'    /    '+(Path(c['file'][0]).name if 'file' in c else '   /   '.join(filter(None,[c.get('category'),c.get('city'),c.get('region'),c.get('country')]))).upper())
        self.gauge.value=n/t;self.gauge.update()
        unit='complete leads' if c.get('full') else 'legacy emails'
        self.runMetric.setText(f"{n:,} / {t:,} {unit}    ·    {t-n:,} remaining")
        self.progress.setRange(0,t);self.progress.setValue(n)
        self.pause.setEnabled(n<t and bool(c.get("full")))
        if not self.active(): self.pause.setText(('Resume' if c.get('full') else 'History') if n<t else 'Complete')
        from storage import run_note,run_totals
        complete=n>=t
        if not self.active() or complete:
            self.pause.setText(('Resume' if c.get('full') else 'History') if n<t else 'Complete')
            self.message.setText('Target reached. Your contacts are ready to export.' if complete else r['state']+'   '+run_note(r['state'],r['note']))
        totals=run_totals(self.db,self.r,complete)
        if c.get('full'):
            with_missing={k:sum(v for s,v in totals if s.startswith('Missing ') and k in s) for k in ('owner','email','Instagram','followers')}
            self.stats.setText('Discovered '+str(sum(v for _,v in totals))+'    ·    Complete '+str(n)+'    ·    Duplicates '+str(sum(v for s,v in totals if s.startswith('Duplicate')))+'\nMissing fields (can overlap)    '+ '    ·    '.join(f'{k} {v}' for k,v in with_missing.items()))
        else:
            self.stats.setText('Legacy email run    ·    '+str(n)+' saved emails')
    def save(self,ext):
        if not self.r:return
        f=QFileDialog.getSaveFileName(self,'Export',f'Leads-{self.r}.{ext}',f'{ext.upper()} (*.{ext})')[0]
        if f:export(self.db,self.r,f);self.statusBar().showMessage('Saved '+f,6000)
    def leads(self,l):
        self.query=line('Search business, email, location or category');self.query.returnPressed.connect(lambda:self.page(0))
        bar(l,self.query,btn('Search',lambda:self.page(0)),btn('Previous',lambda:self.page(-100)),btn('Next',lambda:self.page(100)))
        self.table=grid(['ID','Owner Name','Email','Business Name','Instagram Page','Followers','City','Run']);self.table.cellClicked.connect(self.detail);l.addWidget(self.table)
        self.details=QTextEdit();self.details.setReadOnly(True);self.details.setPlaceholderText('Choose a business to see contact details and sources.');l.addWidget(self.details)
    def page(self,d):
        self.offset=max(0,self.offset+d) if d else 0;self.showleads()
    def showleads(self):
        results=self.db.execute("select id,coalesce(json_extract(data,'$.owner'),''),email,coalesce(json_extract(data,'$.name'),''),coalesce(json_extract(data,'$.instagram'),''),coalesce(json_extract(data,'$.followers'),''),json_extract(data,'$.city'),run from leads where data like ? order by id desc limit 100 offset ?",('%'+self.query.text()+'%',self.offset)).fetchall()
        fill(self.table,results);self.details.clear()
    def detail(self,i,j):
        x=self.db.execute('select * from leads where id=?',(self.table.item(i,0).text(),)).fetchone()
        self.details.setPlainText('Captured UTC   '+x['created']+'\n'+'\n'.join(k.title()+'   '+str(v) for k,v in json.loads(x['data']).items() if v))
    def settings(self,l):
        l.addWidget(label('Instagram Business Discovery • optional authorized Meta access for this session','sub'))
        self.igid=line('Your professional Instagram account ID')
        self.igtoken=line('Facebook Graph access token')
        self.igtoken.setEchoMode(QLineEdit.Password)
        def apply_meta():
            uid=self.igid.text().strip()
            token=self.igtoken.text().strip()
            if not uid.isdecimal() or not token:return self.alert('Enter the account ID and token.')
            os.environ.update(LF_IG_ID=uid,LF_IG_TOKEN=token)
            self.igtoken.clear()
            self.statusBar().showMessage('Credentials set for this session. Access checked during lookup.',6000)
        bar(l,self.igid,self.igtoken,btn('Use for session',apply_meta))
        l.addWidget(label(str(self.path),'sub'))
        bar(l,btn('Back up database',self.backup),btn('Restore backup',self.restore),btn('Clear datasets',self.clearcache),None)
        self.exclude=QTextEdit();self.exclude.setPlaceholderText('Emails to exclude, one per line')
        self.exclude.setPlainText('\n'.join(x[0] for x in self.db.execute('select email from suppressed')))
        l.addWidget(label('Suppression list'));l.addWidget(self.exclude)
        bar(l,btn('Save exclusions',self.suppress,True),None)
        l.addWidget(label('Exclusions apply to new results and exports. Local history remains available. Published emails do not guarantee delivery.','sub'))
    def suppress(self):
        with self.db:
            self.db.execute('delete from suppressed')
            self.db.executemany('insert or ignore into suppressed values(?)',[(e,) for e in emails(self.exclude.toPlainText())])
        self.statusBar().showMessage('Exclusions saved',4000)
    def backup(self):
        f=QFileDialog.getSaveFileName(self,'Backup','LeadFinder-backup.db','Database (*.db)')[0]
        if f and Path(f).resolve()!=self.path.resolve():
            dst=sqlite3.connect(f);self.db.backup(dst);dst.close()
    def restore(self):
        if self.active():return self.alert('Stop the current run first.')
        f=QFileDialog.getOpenFileName(self,'Restore','','Database (*.db)')[0]
        if f and Path(f).resolve()!=self.path.resolve() and self.question('Replace current history with this backup? Recent contacts may be lost.'):
            src=sqlite3.connect(f)
            for table in ['runs','jobs','addresses','leads','suppressed','identities','exports']:src.execute('select * from '+table+' limit 1')
            src.backup(self.db);src.close()
            QMessageBox.information(self,'Restored','Reopen Lead Finder to continue.');self.close()
    def clearcache(self):
        if self.active():return self.alert('Stop the current run first.')
        d=self.path.parent/'cache'
        if d.exists() and self.question('Remove cached regional downloads? Lead history stays saved.'):shutil.rmtree(d)
    def closeEvent(self,event):
        if self.active():
            self.stop();event.ignore();self.statusBar().showMessage('Stopping. Close again when the run stops.');return
        self.db.close();self.lock.unlock();event.accept()

if __name__=='__main__':
    app=QApplication(sys.argv);app.setStyle('Fusion')
    pal=app.palette()
    for role,color in [(QPalette.Window,'#11151c'),(QPalette.Base,'#171d27'),(QPalette.Text,'#eef1f6'),(QPalette.Button,'#252c38'),(QPalette.ButtonText,'white'),(QPalette.WindowText,'white'),(QPalette.Highlight,'#a57b39'),(QPalette.PlaceholderText,'#98a5b5')]:pal.setColor(role,QColor(color))
    app.setPalette(pal);app.setStyleSheet(style)
    def error(t,v,tb):QMessageBox.critical(None,'Lead Finder',str(v)[:500])
    sys.excepthook=error
    if '--self-test' in sys.argv:
        from PySide6.QtGui import QFontDatabase
        for font in ['segoeui','segoeuib','seguisb']:
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font+'.ttf')
        from checks import verify
        verify(app,Window,Path(sys.argv[-1]))
    else:
        win=Window();win.show();sys.exit(app.exec())


