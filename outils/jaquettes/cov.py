import json,urllib.request,urllib.parse,io,os,re,time
from concurrent.futures import ThreadPoolExecutor as T
from PIL import Image
S=[(i,x) for i,x in enumerate(json.load(open('sel.json'))) if x['reg']=='EU' and x['p'] not in('Nintendo DS','Wii','PlayStation 2','PSP')]
def get(pp,n):
    n=re.sub(r'[&*/:`<>?\\|"]','_',n)
    u="https://raw.githubusercontent.com/libretro-thumbnails/"+pp.replace(' ','_')+"/master/Named_Boxarts/"+urllib.parse.quote(n)+".png"
    for a in range(4):
        try:return urllib.request.urlopen(u,timeout=40).read()
        except urllib.error.HTTPError as e:
            if e.code==404:return None
            time.sleep(5*(a+1))
        except Exception:time.sleep(2)
    return b'ERR'
def go(a):
    i,x=a;f=f'cov/{i}.jpg'
    if os.path.exists(f):return 'ok'
    d=get(x['pp'],x['n'])
    if d and len(d)<400 and d[-4:]==b'.png':d=get(x['pp'],d.decode('utf8','replace').split('/')[-1][:-4])
    if not d:return 'abs'
    try:
        im=Image.open(io.BytesIO(d)).convert('RGBA');bg=Image.new('RGBA',im.size,'white');bg.alpha_composite(im);im=bg.convert('RGB');im.thumbnail((640,640));im.save(f,quality=88);return 'ok'
    except Exception:return 'err'
import collections
c=collections.Counter()
with T(16) as p:
    for k,r in enumerate(p.map(go,S)):
        c[r]+=1
        if k%500==0:print(k,len(S),dict(c),flush=True)
print('FIN',dict(c))
