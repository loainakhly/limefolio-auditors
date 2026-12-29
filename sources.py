"""US issuers (PCAOB Form AP) and Tel Aviv listings (MAYA)."""
import csv, io, json, re, time, zipfile
from datetime import date, datetime, timedelta
import requests

PCAOB = 'https://assets.pcaobus.org/firm-filings/FirmFilings.zip'
MAPPING = 'https://raw.githubusercontent.com/jadchaar/sec-cik-mapper/main/mappings/stocks/ticker_to_cik.json'
MAYA = 'https://maya.tase.co.il/api/v1/reports/etfs'
BASE = 'https://mayafiles.tase.co.il/'

def download(url, seconds=15):
    response=requests.get(url,timeout=(4,seconds))
    response.raise_for_status()
    return response.content

def pcaob(blob, tickers):
    # Match only issuer audits. Retirement plans regularly share a CIK.
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.getinfo('FirmFilings.csv').file_size < 250_000_000
        rows=csv.reader(io.TextIOWrapper(z.open('FirmFilings.csv'),encoding='utf-8-sig',errors='replace'))
        header=next(rows)
        assert [header[i] for i in (1,3,16,19,23)]==['Latest Form AP Filing','Firm Name','Audit Report Type','Issuer CIK','Audit Report Date']
        latest={}
        for row in rows:
            if len(row)<25 or row[1]!='1' or row[16]!='Issuer, other than Employee Benefit Plan or Investment Company' or not row[19].isdigit():continue
            try:
                m,d,y=map(int,row[23].split()[0].split('/'))
                published=date(y,m,d)
            except (IndexError,ValueError):continue
            if not date.today()-timedelta(days=550)<=published<=date.today():continue
            cik=str(int(row[19]))
            item=[published.isoformat(),row[0],row[2],' '.join(row[3].split()),row[18].strip()]
            if cik not in latest or item[0]>latest[cik][0] or (item[0]==latest[cik][0] and is_deloitte(item[3])):
                latest[cik]=item
    results={ticker:[str(int(cik)),*latest[str(int(cik))]] for ticker,cik in tickers.items()
             if str(cik).isdigit() and str(int(cik)) in latest and re.fullmatch(r'[A-Z0-9.-]{1,20}',ticker)}
    if len(results)<3000:raise ValueError('US coverage below minimum')
    return results

def is_deloitte(name):
    return bool(re.search(r'\bdeloitte\b|בריטמן\s*אלמגור\s*ז[ו]?הר',name,re.I))

def us_feed():
    try:
        mapping=json.loads(download('https://www.sec.gov/files/company_tickers.json',6))
        tickers={x['ticker']:x['cik_str'] for x in mapping.values()}
        source='SEC'
    except Exception:
        tickers=json.loads(download(MAPPING,8))
        source='SEC CIK Mapper'
    return pcaob(download(PCAOB,22),tickers),source

def auditor(text):
    raw=re.sub(r'\s','',text.lower())
    firms={'Strauss Lazar':'שטראוסלזר','EY':r'קסירר|קוסטפורר|ey\.com','KPMG':'סומךחייקין|kpmg',
           'Grant Thornton':'פאהןקנה|grantthornton|gtfk','BDO':'זיוהאפט|bdo','PwC':'קסלמן|pwc',
           'Deloitte':'deloitte|בריטמןאלמגורזוהר|בריטמןאלמגורזהר'}
    hits=[k for k,v in firms.items() if re.search(v,raw)]
    return hits[0] if len(hits)==1 else None

def extract(report,body,funds):
    if report['formId']=='ק210':
        import pymupdf
        with pymupdf.open(stream=body,filetype='pdf') as pdf:
            pages=[pdf[i].get_text() for i in range(min(len(pdf),6))]
        cover=re.sub(r'\s','', ''.join(pages))[:1300]
        ids=set(re.findall(r'1[12]\d{5}',cover)) & funds.keys()
        if len(ids)!=1:return set(),None
        opinion=[p for p in pages if 'ביקרנו' in re.sub(r'\s','',p)]
        return ids,auditor(' '.join(opinion))
    from bs4 import BeautifulSoup
    text=BeautifulSoup(body,'html.parser').get_text(' ',strip=True)
    ids=set(re.findall(r'1[12]\d{5}',text)) & funds.keys()
    return ids,auditor(report['title']) if 'מינוי' in report['title'] else None

def israel(funds,seen,deadline):
    today=date.today()
    request={'eventsIds':[5205,5206,5622],'fromDate':str(today-timedelta(days=45)),'toDate':str(today),'limit':20,'offset':0}
    reports=[]
    for offset in range(0,600,20):
        r=requests.post(MAYA,json=dict(request,offset=offset),timeout=(3,5))
        r.raise_for_status()
        rows=r.json()
        if not isinstance(rows,list):raise ValueError('unexpected filing index')
        reports.extend(rows)
        if len(rows)<20:break
        if time.monotonic()>deadline:raise TimeoutError("MAYA index incomplete")
    checked=0
    for row in reports:
        rid=str(row['id'])
        if rid in seen:continue
        if time.monotonic()>deadline:raise TimeoutError("MAYA screening incomplete")
        typ='pdf1' if row['formId']=='ק210' else 'htm'
        path=next((p['url'] for p in row['attachments'] if p['fileType']==typ),None)
        if not path or not re.fullmatch(r'r(?:pdf|htm)/[\d-]+/[HP]\d+(?:-\d+)?\.(?:pdf|htm)',path,re.I):continue
        checked+=1
        try:
            ids,firm=extract(row,download(BASE+path,5),funds)
            seen[rid]='matched' if ids and firm else 'review'
            for k in ids:
                current=funds[k]
                if not firm or current[4] or current[1]>=row['publishDate'][:10]:continue
                funds[k]=[firm,row['publishDate'][:10],BASE+path,current[3],'']
        except Exception:continue
    return {'reports':len(reports),'processed':checked,'review':sum(x=='review' for x in seen.values())}

def umbrella_opinion(body,entity):
    import pymupdf
    with pymupdf.open(stream=body,filetype='pdf') as doc:
        pages=[' '.join(doc[i].get_text().lower().split()) for i in range(min(95,len(doc)))]
    if not pages or entity.lower() not in pages[0] or 'annual report' not in pages[0]:
        return None
    year=re.search(r'year ended (\d{1,2} [a-z]+ \d{4})',pages[0])
    if not year:return None
    end=datetime.strptime(year[1],'%d %B %Y').date()
    if end>date.today():return None
    for i,page in enumerate(pages):
        if not ('independent auditor' in page and entity.lower() in page and 'opinion' in page):continue
        opinion=' '.join(pages[i:i+10])
        for signature,firm in [('for and on behalf of deloitte ireland llp','Deloitte Ireland LLP'),
                ('kpmg chartered accountants, statutory audit firm','KPMG'),
                ('pricewaterhousecoopers chartered accountants and statutory audit firm','PwC')]:
            if signature in opinion:return str(end),firm
    return None

def foreign(state,deadline):
    funds=state['etf']
    entities={v[3].lower() for v in funds.values() if v[4]}
    seen=state.setdefault('umbrellaReports',{})
    today=date.today()
    for offset in range(0,400,20):
        if time.monotonic()>deadline:raise TimeoutError("Foreign screening incomplete")
        r=requests.post(MAYA.replace('/etfs','/foreign-etfs'),json={'limit':20,'offset':offset,
            'fromDate':str(today-timedelta(days=90)),'toDate':str(today)},timeout=(3,5))
        r.raise_for_status()
        rows=r.json()
        for row in rows:
            if time.monotonic()>deadline:raise TimeoutError('Foreign screening incomplete')
            rid=str(row['id'])
            title=row['title'].lower()
            if rid in seen or 'כספי' not in title or 'בלתי' in title:continue
            matches=[e for e in entities if e in title]
            if len(matches)!=1:continue
            entity=matches[0]
            path=next((a['url'] for a in row['attachments'] if a['fileType']=='pdf1' and a['fileSize']<25000),None)
            if not path or not re.fullmatch(r'rpdf/[\d-]+/P\d+-\d+\.pdf',path,re.I):continue
            opinion=umbrella_opinion(download(BASE+path,10),entity)
            if not opinion:
                seen[rid]='review'
                continue
            end,firm=opinion
            for key,v in funds.items():
                if v[3].lower()!=entity or not v[4]:continue
                prior=v[1] if re.match(r'^\d{4}-',v[1]) else datetime.strptime(v[1],'%d %B %Y').date().isoformat()
                if end>=prior:funds[key]=[firm,end,BASE+path,v[3],v[4]]
            seen[rid]=[entity,end,firm]
        if len(rows)<20:break
