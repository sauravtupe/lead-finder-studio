"""Public contact parsing. Priority and exclusion rules adapted from scraper.py."""
import re, ipaddress, socket, time, threading
from urllib.parse import urljoin, urlsplit, unquote
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

email_re = re.compile(r'[\w.%+-]+@[\w.-]+\.[a-zA-Z]{2,}')
priority = ['info','contact','hello','sales','office','enquiries','support']
excluded = {'johndoe','john.doe','janedoe','you','your','youremail','your-email','example','name','email','test','sample','username','user','noreply','donotreply'}
def emails(text):
    text = re.sub(r'\s*(?:\[at\]|\(at\))\s*','@',unquote(text.lower()))
    text = re.sub(r'\s*(?:\[dot\]|\(dot\))\s*','.',text)
    for e in email_re.findall(text):
        a,d = e.split('@')
        if (a.replace('-','') in excluded or d in ('example.com','example.org','example.net','domain.com','yourdomain.com','email.com')
            or d.endswith(('.png','.jpg','.webp','.svg','.jpeg','.gif','sentry.io','wixpress.com','.js','.css','.invalid'))
            or '..' in e or a.startswith('.') or a.endswith('.') or len(a)>64 or len(e)>254
            or not all(re.fullmatch('[a-z0-9](?:[a-z0-9-]*[a-z0-9])?',p) for p in d.split('.'))):
            continue
        yield e

def url(s):
    s = s.strip()
    if not s: return ''
    if s.startswith('//'): return 'https:'+s
    return s if '://' in s else 'https://'+s

def host(s):
    return (urlsplit(url(s)).hostname or '').lower().removeprefix('www.').rstrip('.')

def instagram(s):
    if host(s)!='instagram.com': return ''
    p=urlsplit(url(s)).path.strip('/')
    if p.lower() not in ('p','reel','reels','tv','share','stories','explore','accounts','direct') and re.fullmatch(r'[\w.]{1,30}',p):
        return 'https://www.instagram.com/'+p
    return ''

def rank(e,domain):
    a,d=e.split('@')
    return (not (domain==d or domain.endswith('.'+d)),priority.index(a) if a in priority else 10,e)

def parse(html,base):
    soup=BeautifulSoup(html,'html.parser')
    texts=[soup.get_text(' ',strip=True)]
    texts.extend(s.get_text() for s in soup.select('script[type="application/ld+json"]'))
    links=[]
    insta=''
    for a in soup.select('a[href]'):
        h=a['href'].strip()
        if h.lower().startswith('mailto:'):
            texts.append(h.split('?')[0])
            continue
        try:
            u=urljoin(base,h).split('#')[0]
            insta=insta or instagram(u)
            if host(u)==host(base) and re.search('contact|about|team|locations|impressum|kontakt|staff|reach-us',h+' '+a.get_text(),re.I):
                links.append(u)
        except ValueError: continue
    return set(emails(' '.join(texts))),insta,links

# Connect to the validated IP, retaining TLS hostname checks and HTTP Host.
import urllib3, certifi
from collections import defaultdict
locks=defaultdict(threading.Lock)
last={}
agent='LeadFinderBot'
def get(u,limit=2000000):
    p=urlsplit(u)
    if p.scheme not in ('http','https') or not p.hostname or p.username is not None or p.port not in (None,80,443):
        raise ValueError('Invalid URL')
    h=p.hostname.encode('idna').decode()
    ips=[x[4][0] for x in socket.getaddrinfo(h,p.port or 443,type=socket.SOCK_STREAM)]
    if not ips or any(not ipaddress.ip_address(i).is_global or ipaddress.ip_address(i).is_multicast for i in ips):
        raise ValueError('Non-public destination')
    with locks[h]:
        time.sleep(max(0,last.get(h,0)+2-time.monotonic()))
        last[h]=time.monotonic()
        pool=(urllib3.HTTPSConnectionPool(ips[0],p.port or 443,assert_hostname=h,server_hostname=h,cert_reqs='CERT_REQUIRED',ca_certs=certifi.where())
              if p.scheme=='https' else urllib3.HTTPConnectionPool(ips[0],p.port or 80))
        with pool:
            path=requests.utils.requote_uri((p.path or '/')+('?'+p.query if p.query else ''))
            r=pool.urlopen('GET',path,headers={'Host':h,'User-Agent':agent,'Accept-Encoding':'identity'},timeout=8,redirect=False,retries=False,preload_content=False)
            try:
                body=r.read(limit+1,decode_content=False)
                if len(body)>limit: raise ValueError('Page too large')
                return r.status,r.headers,body
            finally: r.close()

def fetch(u):
    for n in range(2):
        try:
            result=get(u)
        except urllib3.exceptions.HTTPError:
            if n==1: raise
            time.sleep(2**n)
            continue
        code,headers,_=result
        if code not in (429,500,502,503,504) or n==1: return result
        delay=headers.get('Retry-After',str(2**n))
        if not delay.isdigit() or int(delay)>30: return result
        time.sleep(int(delay))

import os,json
from datetime import datetime,timezone

def valid_owner(value):
    value=' '.join(value.split())
    if value.casefold() in ('not available','not found','unknown owner','no owner','business owner'): return ''
    return value if re.fullmatch(r"[^\W\d_][^\W\d_.'’-]*(?:[.'’-][^\W\d_]*)*(?: [^\W\d_][^\d_@,:;/!?|()\n]{0,40}){1,4}",value) and 2<=len(value.split())<=5 else ''

def profile_data(row,html,page):
    soup=BeautifulSoup(html,'html.parser')
    for script in soup.select('script[type="application/ld+json"]'):
        try: pending=[json.loads(script.get_text())]
        except (ValueError,RecursionError):continue
        while pending:
            entry=pending.pop()
            if isinstance(entry,list):
                pending.extend(entry)
                continue
            if not isinstance(entry,dict):continue
            pending.extend(entry[k] for k in ('@graph','employee','owner','founder','member') if k in entry)
            if entry.get('@type')=='Person' and re.search(r'\b(?:owner|proprietor)\b',str(entry.get('jobTitle','')),re.I):
                owner=valid_owner(str(entry.get('name','')))
                if owner and not row.get('owner'):row.update(owner=owner,owner_source=page)
            if entry.get('@type') in ('LocalBusiness','Organization','ProfessionalService'):
                socials=entry.get('sameAs',[])
                if isinstance(socials,str):socials=[socials]
                if isinstance(socials,list):
                    for link in socials:
                        if isinstance(link,str) and not row.get('instagram'):row['instagram']=instagram(link)
    for widget in soup.select('[data-instagram-username][data-followers-count]'):
        handle=widget['data-instagram-username'].strip().lstrip('@')
        count=widget['data-followers-count']
        if row.get('instagram') and handle.lower()==row['instagram'].split('/')[-1].lower() and re.fullmatch('[0-9]{1,12}',count):
            row.update(followers=int(count),followers_source=page)
    for node in soup(['script','style','noscript']): node.decompose()
    title=r'(?-i:[A-ZÀ-Þ][a-zà-ÿ’\'-]+(?: [A-ZÀ-Þ][a-zà-ÿ’\'-]+){1,3})'
    fragments=list(soup.stripped_strings)
    for index,line in enumerate(fragments):
        if line.lower().strip(' :,-') in ('owner','co-owner','business owner','proprietor','owned by') and index+1<len(fragments):
            nextline=fragments[index+1].strip()
            if re.fullmatch(title,nextline) and valid_owner(nextline) and not row.get('owner'):
                row.update(owner=nextline,owner_source=page)
        if row.get('owner'):break
        for pat in [r'\b(?:owner|owned by|proprietor|co-owner)\s*[:\-–—]\s*('+title+r')(?=$|[,|.])',
                    r'\b(?:owned by|meet the owner[,]?)\s+('+title+r')(?=$|[,|.])',
                    r'^('+title+r')\s*[,|–—-]\s*(?:co-)?owner\b']:
            m=re.search(pat,line.strip(),re.I)
            if m and valid_owner(m[1]):
                row.update(owner=m[1],owner_source=page)
                break
    if not row.get('instagram') or row.get('followers') is not None:return
    for link in soup.select('a[href]'):
        try:
            if instagram(link['href']).lower()!=row['instagram'].lower():continue
        except ValueError:continue
        match=re.search(r'(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+) +followers\b',link.get_text(' ',strip=True),re.I)
        if match:
            row.update(followers=int(match[1].replace(',','')),followers_source=page)
            break

meta_lock=threading.Lock()
def meta_count(row):
    uid=os.getenv('LF_IG_ID','')
    token=os.getenv('LF_IG_TOKEN','')
    if not uid.isdecimal() or not token:return
    handle=row['instagram'].split('/')[-1]
    if not re.fullmatch('[A-Za-z0-9_.]{1,30}',handle):return
    try:
        with meta_lock:
            response=requests.get('https://graph.facebook.com/v27.0/'+uid,params={'fields':'business_discovery.username('+handle+'){username,followers_count}'},headers={'Authorization':'Bearer '+token},timeout=10,allow_redirects=False)
            data=response.json().get('business_discovery',{})
            number=data.get('followers_count')
            if data.get('username','').lower()==handle.lower() and type(number)==int and number>=0:
                row.update(followers=number,followers_source='Meta Business Discovery')
    except (requests.RequestException,ValueError,AttributeError):pass

def complete(row,check=lambda:None):
    row['owner']=valid_owner(row.get('owner',''))
    raw=str(row.get('followers','')).strip()
    row['followers']=int(raw.replace(',','')) if re.fullmatch(r'\d{1,12}|\d{1,3}(?:,\d{3}){1,3}',raw) else None
    if row['owner']:row.setdefault('owner_source',row['source'])
    if row['followers'] is not None:row.setdefault('followers_source',row['source'])
    handle=row.get('instagram','').strip()
    if re.fullmatch(r'@?[a-zA-Z0-9_.]{1,30}',handle):row['instagram']='https://instagram.com/'+handle.lstrip('@')
    if not instagram(row.get('instagram','')):row['followers']=None
    row['_full']=True
    enrich(row,check)
    if row.get('instagram') and row.get('followers') is None:
        check()
        meta_count(row)
    row['checked']=datetime.now(timezone.utc).isoformat(timespec='seconds')
    return row

def enrich(row,check=lambda:None):
    found={e:row['source'] for e in emails(row.get('email',''))}
    row['found']=found
    row['instagram']=instagram(row.get('instagram',''))
    site=url(row.get('website',''))
    row['website']=site
    if host(site)=='instagram.com':
        row['instagram']=row['instagram'] or instagram(site)
        site=''
    if not site:
        row['reason']='Missing website'
        return row
    full=row.get('_full')
    if full and found and row.get('owner') and row['instagram'] and row.get('followers') is not None:return row
    if not full and found and row['source'].startswith(('Overture','© OpenStreetMap')):
        return row
    deadline=time.monotonic()+32
    seen=set()
    rules={}
    queue=[site]
    while queue and len(seen)<6 and time.monotonic()<deadline:
        check()
        u=queue.pop(0)
        if u in seen: continue
        seen.add(u)
        try:
            for hop in range(5):
                check()
                if time.monotonic()>deadline: raise TimeoutError("Website timed out")
                base=urljoin(u,'/robots.txt')
                if base not in rules:
                    status,headers,data=fetch(base)
                    for _ in range(3):
                        if status not in (301,302,303,307,308): break
                        dest=urljoin(base,headers['Location'])
                        if host(dest)!=host(site): break
                        status,headers,data=fetch(dest)
                    if status not in (200,404,410): raise ValueError('Robots unavailable')
                    robot=RobotFileParser()
                    robot.parse(data.decode('utf8','ignore').splitlines() if status==200 else [])
                    rules[base]=robot
                robot=rules[base]
                if not robot.can_fetch(agent,u) or (robot.crawl_delay(agent) or 0)>2:
                    raise ValueError('Robots restriction')
                status,headers,data=fetch(u)
                if status not in (301,302,303,307,308): break
                u=urljoin(u,headers['Location'])
                if host(u)!=host(site): raise ValueError('External redirect')
            if status!=200: raise ValueError('HTTP '+str(status))
            if 'html' not in headers.get('Content-Type','').lower(): raise ValueError('Not HTML')
            if b'captcha challenge' in data.lower(): raise ValueError('Blocked')
            es,ig,links=parse(data,u)
            for e in es: found.setdefault(e,u)
            row['instagram']=row['instagram'] or ig
            queue.extend(sorted(links[:12],key=lambda link:'contact' not in link.lower()))
            if full:
                profile_data(row,data,u)
                if found and row['instagram'] and row.get('owner') and row.get('followers') is not None:break
            elif found and (row['instagram'] or len(seen)>=2): break
        except Exception as e:
            row['reason']=str(e)[:120]
            if len(seen)==1: break
    return row

