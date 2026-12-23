import json, re, time, os, shutil, xml.etree.ElementTree as ET
from pathlib import Path
import requests
from shapely.geometry import shape, Point
from shapely import prepare

S3='https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/'
synonyms={'dentist':'dental,dentistry,dentists','real estate':'estate agent,realtor,real estate agency','restaurant':'restaurants,food and drink','hotel':'hotels,accommodation','lawyer':'lawyers,attorney,legal services','salon':'hairdresser,beauty','plumber':'plumbing','doctor':'doctors,physician'}
synonyms['dentist']+=',dentisit,dentisits'
synonyms['financial coach']='finance coaches,finance coach,financial coaching,financial coaches,money coach,money coaching,financial wellness coach,budget coach'
def clean(t): return re.sub(r'[\W_]+',' ',t.casefold()).strip()
from functools import lru_cache
synonyms.update({
    'restaurant':'restaurants,restaurant service',
    'salon':'hair salon,beauty salon,hairdresser,hair stylist',
    'dentist':'dentists,dental,dentistry,dentisit,dentisits,orthodontist',
    'real estate agent':'estate agent,realtor,real estate agency,real estate broker',
    'real estate':'real estate agent,real estate agency,realtor,estate agent,real estate broker',
    'lawyer':'attorney,law firm',
    'doctor':'physician,medical doctor',
    'gym':'gyms,fitness center,fitness centre,health club',
    'coffee shop':'coffeehouse,coffee house,cafe',
    'roofers':'roofer,roofing',
    'bakery':'bakeries,bake shop',
    'coach':'coaches,coaching',
})
def forms(word):
    result={word}
    if word.endswith('ies') and len(word)>4: result.add(word[:-3]+'y')
    elif word.endswith(('ches','shes','sses','xes','zes')): result.add(word[:-2])
    elif word.endswith('s') and not word.endswith(('ss','us','is','ics','ness')) and len(word)>3:result.add(word[:-1])
    return result

@lru_cache(maxsize=512)
def groups(query):
    result=[]
    for part in query.split(','):
        word=clean(part)
        if not word: continue
        labels=forms(word)
        if word.endswith('y') and not word.endswith(('ay','ey','oy','uy')):labels.add(word[:-1]+'ies')
        for main,alts in synonyms.items():
            group={main,*alts.split(',')}
            if group & forms(word):
                labels.update(group)
        for term in list(labels):
            if term.endswith(' coach'): labels.add(term+'ing')
            elif term.endswith(' coaching'): labels.add(term[:-3])
        result.append(frozenset(labels))
    return tuple(result)
def terms(q):
    return sorted(set().union(*groups(q)))

def request(link,**kwargs):
    h=kwargs.pop('headers',{})
    for attempt in range(2):
        try:
            r=requests.get(link,headers={'User-Agent':'LeadFinderWindows/1.1 (manual regional search)',**h},timeout=(6,22),**kwargs)
            r.raise_for_status()
            return r
        except (requests.ConnectionError,requests.Timeout):
            if attempt: raise
            time.sleep(2)

def region(c,cache):
    import hashlib
    query=', '.join(filter(None,[c['city'],c['region'],c['country']]))
    if c['iso']=='US' and not c['city']:
        states=json.loads(Path(__file__).with_name('states.json').read_text())
        for name,geo in states.items():
            if clean(name)==clean(c['region']):
                return query,shape(geo)
    f=cache/(hashlib.sha256(query.encode()).hexdigest()+'.json')
    if not f.exists():
        time.sleep(1.1)
        results=request('https://nominatim.openstreetmap.org/search',params=dict(q=query,countrycodes=c['iso'],format='jsonv2',polygon_geojson=1,limit=3)).json()
        place=next((p for p in results if 'Polygon' in p['geojson']['type']),None)
        if not place: raise ValueError('No boundary found. Check spelling or try a larger region.')
        f.write_text(json.dumps(place),encoding='utf8')
    place=json.loads(f.read_text(encoding='utf8'))
    return place['display_name'],shape(place['geojson'])

def geofile(poly,c):
    candidates=[]
    for feature in request('https://download.geofabrik.de/index-v1.json').json()['features']:
        info=feature['properties']
        link=info['urls'].get('pbf','')
        if not link.startswith('https://download.geofabrik.de/') or not feature.get('geometry'): continue
        area=shape(feature['geometry'])
        if not area.intersects(poly): continue
        if area.covers(poly) or clean(info['name']) in [clean(c['region']),clean(c['country'])] and area.covers(poly.representative_point()):
            candidates.append((area.area,link))
    if not candidates: raise ValueError('No matching regional extract')
    return min(candidates)[1]

def download(link,cache,check,progress,confirm):
    path=cache/link.split('/')[-1]
    if path.exists(): return path
    partial=path.with_suffix('.partial')
    offset=partial.stat().st_size if partial.exists() else 0
    tag=partial.with_suffix('.etag')
    headers={'Range':f'bytes={offset}-','If-Range':tag.read_text()} if offset and tag.exists() else {}
    with request(link,stream=True,headers=headers) as r:
        if r.status_code!=206: offset=0
        size=int(r.headers.get('Content-Length',0))+offset
        free=shutil.disk_usage(cache).free
        if size-offset>free: raise ValueError('Insufficient disk space')
        if not confirm(f'{path.name}\nDownload size: {round(size/1e6)} MB (0 = unknown)\nFree disk: {free/1e9:.1f} GB\nContinue?'):
            raise ValueError('Download declined')
        tag.write_text(r.headers.get('ETag',''))
        with partial.open('ab' if offset else 'wb') as f:
            for chunk in r.iter_content(1024*1024):
                check()
                f.write(chunk)
                progress(f'Downloaded {f.tell()//1000000} MB')
        if size and partial.stat().st_size!=size: raise ValueError('Incomplete download')
    partial.replace(path)
    return path

def osm(c,poly,cache,check,progress,confirm):
    import osmium
    path=download(geofile(poly,c),cache,check,progress,confirm)
    labels=terms(c['category'])
    stamp=time.strftime('%Y-%m-%d',time.localtime(path.stat().st_mtime))
    for i,obj in enumerate(osmium.FileProcessor(str(path),osmium.osm.NODE|osmium.osm.WAY)):
        if i%20000==0:
            check()
            progress(f'OpenStreetMap · {i:,} objects checked')
        if not obj.is_node(): continue
        t=obj.tags
        if 'name' not in t: continue
        cat=' '.join(t.get(k,'') for k in ('shop','office','amenity','craft','tourism','healthcare','cuisine'))
        if not any(x in clean(cat+' '+t['name']) for x in labels): continue
        if not poly.covers(Point(obj.location.lon,obj.location.lat)): continue
        ig=t.get('contact:instagram',t.get('instagram',''))
        if ig and '/' not in ig: ig='https://instagram.com/'+ig.lstrip('@')
        yield dict(sid='osm/node/'+str(obj.id),name=t['name'],category=cat.strip(),country=c['country'],region=c['region'],city=t.get('addr:city',c['city']),
            website=t.get('website',t.get('contact:website','')),phone=t.get('phone',t.get('contact:phone','')),email=t.get('email',t.get('contact:email','')),
            instagram=ig,address=(t.get('addr:housenumber','')+' '+t.get('addr:street','')).strip(),source='© OpenStreetMap contributors / '+path.name+' '+stamp)

def listing(params,key):
    root=ET.fromstring(request(S3,params=params).content)
    return [el.text for el in root.findall('.//{*}'+key) if el.text]

def relevant(c,row):
    name=clean(row.get('name') or '')
    if not name: return False
    if c.get('region') and row.get('region') and clean(row['region'])!=clean(c['region']): return False
    if c.get('country') and row.get('country') and clean(row['country'])!=clean(c['country']): return False
    category=clean(row.get('category') or '')
    evidence=[name,category,clean(row.get('classification') or '')]
    def hit(t):
        return any((' '+t+' ') in (' '+v+' ') or (' '+t+'s ') in (' '+v+' ') for v in evidence)
    for labels in groups(c['category']):
        if 'coach' in labels or any(t.endswith((' coach',' coaches',' coaching')) for t in labels):
            if re.search(r'\b(bar|grill|hotel|bus|transport|rv|apparel|store|restaurant|tavern|pub|inn|rental|boutique|motor|leasing|sells cars|share my coach|lumberjaxes|automotive|lounge|resort|outlet|institute|university|association|school|training academy|realtor|realty|certification|sales agency|snowcones|shaved ice|lawn care|graphics|luxury coaches)\b',category+' '+name):continue
            if 'coach' in labels:
                if re.search(r'\b(coaching|(?:life|health|business|career|fitness|wellness|executive|leadership|nutrition|financial|soccer|basketball|performance|mindset|relationship) coach)\b',name):return True
            elif any((' '+t+' ') in (' '+name+' ') for t in labels):return True
            continue
        if not any(hit(t) for t in labels): continue
        if 'dentist' in labels and re.search(r'\b(veterinary|veterinarian|animal|lab|laboratories|laboratory|dental supplies|equipment|insurance|school|academy|recruitment|marketing|software)\b',name+' '+category):continue
        if re.search(r'\b(supplies|equipment|software|marketing|training|directory|association|recruitment|wholesale|jobs|insurance|suppliers?)\b',name+' '+category) and not any(t==category or t==name or re.search(r'\b(supplies|equipment|software|marketing|training|directory|association|recruitment|wholesale|jobs|insurance|suppliers?)\b',t) for t in labels):continue
        return True
    return False

def overture(c,poly,cache,check,progress,confirm):
    import hashlib
    token=hashlib.sha256(b'v4'+poly.wkb+json.dumps(terms(c['category'])).encode()).hexdigest()
    path=cache/(token+'.places')
    if path.exists() and time.time()-path.stat().st_mtime<86400:
        progress('Reading saved listings from the last 24 hours')
        with path.open(encoding='utf8') as f:
            for line in f:
                check()
                yield json.loads(line)
        return
    import uuid
    tmp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('w',encoding='utf8') as out:
            for row in places(c,poly,cache,check,progress,confirm):
                out.write(json.dumps(row)+'\n')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    with path.open(encoding='utf8') as f:
        for line in f:
            check()
            yield json.loads(line)

def places(c,poly,cache,check,progress,confirm):
    import duckdb
    releases=listing({'list-type':2,'delimiter':'/','prefix':'release/'},'Prefix')
    prefix=max(x for x in releases if re.fullmatch(r'release/\d{4}-\d\d-\d\d\.\d+/',x))
    parts=listing({'list-type':2,'prefix':prefix+'theme=places/type=place/'},'Key')
    files=[S3+x for x in parts if x.endswith('.parquet')]
    if not files: raise ValueError('No Places release available')
    west,south,east,north=poly.bounds
    labels=terms(c['category'])
    with duckdb.connect(config={'threads':4,'memory_limit':'768MB'}) as db:
        db.execute("SET enable_progress_bar=false")
        ext=Path(__file__).with_name('httpfs.duckdb_extension')
        if ext.exists(): db.execute("LOAD '"+str(ext).replace("'","''")+"'")
        else: db.execute('LOAD httpfs')
        progress('Reading Overture Places · '+prefix)
        query="""select id,names.primary,bbox.xmin,bbox.ymin,websites,emails,phones,socials,addresses,
                 basic_category,cast(taxonomy as varchar),to_json(taxonomy)
                 from read_parquet(?) where bbox.xmin between ? and ? and bbox.ymin between ? and ?
                 and coalesce(operating_status,'') not in ('permanently_closed','closed')"""
        db.execute("SET http_timeout=15000")
        db.execute("SET http_retries=1")
        pattern='|'.join(re.escape(x).replace(r'\ ',r'[ _-]+') for x in labels)
        query+=""" and (len(websites)>0 or len(emails)>0)
                   and regexp_matches(concat_ws(' ', basic_category, names.primary,
                                      cast(taxonomy as varchar)), ?, 'i')"""
        query+=' order by (coalesce(len(emails),0)>0) desc, confidence desc'
        cur=db.execute(query,[files,west,east,south,north,pattern])
        scanned=0
        while batch:=cur.fetchmany(500):
            check()
            scanned+=len(batch)
            progress(f'Overture · {scanned:,} regional listings checked')
            for sid,name,x,y,web,mail,tel,social,addresses,cat,tax,details in batch:
                if not web and not mail: continue
                text=clean(f'{cat} {tax} {name}')
                if len(groups(c['category']))==1 and 'coach' in labels and (not re.search(r'\bcoach(?:es|ing)?\b',text) or re.search(r'\b(bus|motorcoach|charter|handbags|leather goods|fashion accessories|transportation|rv dealer|coach outlet)\b',text)): continue
                if not any(t in text for t in labels) or not poly.covers(Point(x,y)): continue
                a=(addresses or [{}])[0] or {}
                if a.get('country') and len(a['country'])==2 and a['country'].upper()!=c['iso'].upper():continue
                if c['iso']=='US' and c['region'] and a.get('region'):
                    import pycountry
                    code=a['region'].strip().upper().removeprefix('US-')
                    sub=pycountry.subdivisions.get(code='US-'+code) if len(code)==2 else None
                    if sub and clean(sub.name)!=clean(c['region']):continue
                taxinfo=json.loads(details or '{}') or {}
                primary=taxinfo.get('primary','') if isinstance(taxinfo,dict) else ''
                yield dict(sid='ov/'+sid,name=name or '',category=cat or primary or '',classification=primary or '',website=(web or [''])[0] or '',email=' '.join(mail or []),
                    phone=(tel or [''])[0] or '',instagram=next((s for s in social or [] if 'instagram.com/' in s),''),
                    country=c['country'],region=c['region'],city=a.get('locality') or c['city'],address=a.get('freeform') or '',source='Overture Places '+prefix)


def quick(c,poly,cache,check,progress,confirm):
    import hashlib
    labels=terms(c['category'])
    west,south,east,north=poly.bounds
    box=f'({south},{west},{north},{east})'
    pattern='|'.join(x.replace(' ','[ _-]') for x in labels)
    if len(pattern)>600: raise ValueError('Use a shorter category')
    filters=['name','office','amenity','shop','craft','healthcare','tourism','sport']
    if len(groups(c['category']))==1 and 'dentist' in labels: filters=['name','amenity','healthcare']
    elif len(groups(c['category']))==1 and 'financial coach' in labels: filters=['name','office']
    query='[out:json][timeout:18];('+''.join(f'nwr["{k}"~"{pattern}",i]{box};' for k in filters)+');out center;'
    key=cache/(hashlib.sha256(query.encode()).hexdigest()+'.osm.json')
    if key.exists() and time.time()-key.stat().st_mtime<86400:
        payload=json.loads(key.read_text(encoding='utf8'))
    else:
        progress('Searching OpenStreetMap for matching businesses…')
        payload=request('https://overpass-api.de/api/interpreter',params={'data':query}).json()
        if payload.get('remark'): raise ValueError('Map query busy. Try a smaller area.')
        key.write_text(json.dumps(payload),encoding='utf8')
    for item in payload['elements']:
        check()
        t=item.get('tags',{})
        loc=item.get('center',item)
        if 'lon' not in loc or not poly.covers(Point(loc['lon'],loc['lat'])):continue
        web=t.get('website') or t.get('contact:website') or t.get('url','')
        mail=t.get('email') or t.get('contact:email','')
        if not web and not mail:continue
        yield dict(sid=f"osm/{item['type']}/{item['id']}",name=t.get('name',''),category=' '.join(t.get(k,'') for k in filters if k!='name').strip(),website=web,
                   email=mail,phone=t.get('phone',''),address=t.get('addr:street',''),city=t.get('addr:city',c['city']),
                   region=c['region'],country=c['country'],instagram=t.get('contact:instagram',''),source='© OpenStreetMap contributors via Overpass')
