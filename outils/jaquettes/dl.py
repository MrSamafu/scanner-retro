import urllib.request,urllib.parse,os
from plats import P
from concurrent.futures import ThreadPoolExecutor as T
R="https://raw.githubusercontent.com/libretro/libretro-database/master/metadat/"
def g(a):
    k,p=a;f=f"dat/{k}__{p}.dat"
    try:open(f,'wb').write(urllib.request.urlopen(R+k+'/'+urllib.parse.quote(p)+'.dat',timeout=60).read());return (k,p,os.path.getsize(f))
    except Exception as e:return (k,p,str(e))
J=[(k,p) for p in P.values() for k in['no-intro','redump','developer','publisher','releaseyear','genre','maxusers','serial']]
r=list(T(8).map(g,J))
for x in r:
    if isinstance(x[2],str):print(x)
