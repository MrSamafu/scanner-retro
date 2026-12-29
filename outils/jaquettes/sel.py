import re,json,os,collections
from plats import P
def parse(k,p):
    f=f"dat/{k}__{p}.dat"
    t=open(f,encoding='utf8',errors='replace').read() if os.path.exists(f) else ''
    for b in re.split(r'\ngame \(',t)[1:]:
        yield dict(re.findall(r'^\t(\w+) "?(.*?)"?$',b,re.M)),re.findall(r'\bcrc ([0-9A-Fa-f]{8})',b)
BAD=re.compile(r'\((Beta|Proto|Demo|Sample|Pirate|Unl|Aftermarket|Taikenban|Kiosk|Program|Test|Hack|Debug|Promo|Possible|Update|Virtual Console|.*Switch Online|.*Collection|.*Wii|GameCube|Evercade|Retro-Bit|Limited Run|Sega Channel|Tentou|Trade Demo|Rev|v\d|Alt|Disc [2-9]|En,Ja\) \(Rev)[^)]*\)|\[BIOS\]|\[b\]|^Interactive Multi-Game|Action Replay|Trial|Video - ',re.I)
out=[]
for s,p in P.items():
    meta=collections.defaultdict(dict)
    for k,fld in[('developer','developer'),('publisher','publisher'),('releaseyear','releaseyear'),('genre','genre'),('maxusers','users')]:
        for d,c in parse(k,p):
            for x in c:
                if d.get(fld):meta[x.upper()][k]=d[fld]
    g={}
    for k in['no-intro','redump']:
        for d,c in parse(k,p):
            n=d.get('name','')
            if not n or BAD.search(n):continue
            m=re.search(r'\(([^)]*)\)',n);r=m[1] if m else ''
            reg='EU' if re.search('Europe|World|France|Germany|Spain|Italy|United Kingdom|Australia',r) else 'US' if 'USA' in r else 'JP' if 'Japan' in r else None
            if not reg:continue
            t=n.split(' (')[0]
            pri=0 if re.search('Europe|World|France',r) else 1
            e=g.get((t,reg));x=next((meta[y.upper()] for y in c if y.upper() in meta),{})
            if not e or pri<e['pri']:g[t,reg]=dict(n=n,p=s,pp=p,t=t,r=r,reg=reg,serial=d.get('serial',''),pri=pri,**x)
    out+=g.values();c=collections.Counter(x['reg'] for x in g.values());print(s,dict(c),'avec editeur',sum('publisher' in x for x in g.values()))
print(len(out),collections.Counter(x['reg'] for x in out));json.dump(out,open('sel.json','w'),ensure_ascii=False)
