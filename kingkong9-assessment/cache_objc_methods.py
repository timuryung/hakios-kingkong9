"""Read Objective-C method metadata from the local iOS shared cache (no edits)."""
import argparse,bisect,functools,json,struct,mmap,os
from pathlib import Path
P=Path(__file__).resolve().parent
root=Path(r'\\wsl.localhost\Ubuntu\home\port-builder\hakios-kingkong9\system\20F66__iPhone10,3_6')
if os.name!='nt':root=Path('/home/port-builder/hakios-kingkong9/system/20F66__iPhone10,3_6')
ap=argparse.ArgumentParser();ap.add_argument('images',nargs='+');args=ap.parse_args()
files={};maps=[];images=[]
for path in root.glob('dyld_shared_cache_arm64*'):
    if not path.is_file():continue
    f=path.open('rb');header=f.read(0x200)
    if not header.startswith(b'dyld_v1'):f.close();continue
    files[str(path)]=f;offset,count=struct.unpack_from('<II',header,16);assert count<64
    f.seek(offset)
    for _ in range(count):
        start,size,fo,mp,ip=struct.unpack('<QQQII',f.read(32));maps.append((start,size,fo,str(path)))
    if path.name=='dyld_shared_cache_arm64':
        off,count=struct.unpack_from('<II',header,0x1c0);f.seek(off)
        entries=[struct.unpack('<QQQII',f.read(32)) for _ in range(count)]
        for address,_,_,name,_ in entries:
            f.seek(name);images.append((address,f.read(512).split(b'\0')[0].decode()))
maps.sort();starts=[m[0] for m in maps]
# objc4-841.13 method_t::sharedCacheRelativeMethodBase() is @selector(U+1F92F).
# Locate the exact NUL-terminated selector in mapped cache data, not a code-relative base.
bases=[]
for path,f in files.items():
    with mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        at=0
        while True:
            at=data.find(b'\xf0\x9f\xa4\xaf\0',at)
            if at<0:break
            for start,size,fo,mapped_path in maps:
                if path==mapped_path and fo<=at<fo+size:bases.append(start+at-fo)
            at+=5
@functools.lru_cache(maxsize=512)
def page(path,offset):
    f=files[path];f.seek(offset);return f.read(65536)
def read(address,n):
    ix=bisect.bisect_right(starts,address)-1
    if ix<0:return b''
    start,size,offset,path=maps[ix]
    if not start<=address<=address+n<=start+size:return b''
    at=offset+address-start;result=b''
    while len(result)<n:
        base=at&~65535;within=at-base
        chunk=page(path,base)[within:within+n-len(result)]
        if not chunk:return b''
        result+=chunk;at+=len(chunk)
    return result
def ptr(address):
    data=read(address,8)
    return struct.unpack('<Q',data)[0]&0x0000000fffffffff if len(data)==8 else 0
def string(address):
    data=read(address,512).split(b'\0')[0]
    return data.decode('utf8',errors='replace') if data else ''

# libobjc's actual selref resolves the uniqued marker; copies in text/log strings
# are not the base. Validate against both the selector bytes and cache mappings.
objc=[a for a,p in images if p.endswith('/libobjc.A.dylib')]
assert len(objc)==1
at=objc[0]+32;refs=[]
for _ in range(struct.unpack_from('<I',read(objc[0],32),16)[0]):
    cmd,size=struct.unpack('<II',read(at,8))
    if cmd==0x19:
        for i in range(struct.unpack_from('<I',read(at,72),64)[0]):
            sec=read(at+72+i*80,80)
            if sec[:16].split(b'\0')[0]==b'__objc_selrefs':
                va,sz=struct.unpack_from('<QQ',sec,32)
                refs.extend(ptr(p) for p in range(va,va+sz,8) if ptr(p) in bases)
    at+=size
assert len(set(refs))==1,([hex(b) for b in bases],refs)
selector_base=refs[0]
print('Shared-cache selector base',hex(selector_base))
def methods(address,owner,prefix):
    header=read(address,8)
    if not header:return []
    flags,count=struct.unpack('<II',header);size=flags&0xfffc
    if count>10000 or size not in (12,24):return []
    result=[]
    for i in range(count):
        at=address+8+i*size
        if flags&0x80000000:
            raw=read(at,12)
            if len(raw)!=12:continue
            name,types,imp=struct.unpack('<iii',raw)
            name=selector_base+name
            imp=at+8+imp
        else:name=ptr(at);imp=ptr(at+16)
        selector=string(name)
        if selector and imp:result.append({'address':imp,'method':f'{prefix}[{owner} {selector}]'})
    return result
output={}
for wanted in args.images:
    matches=[(a,p) for a,p in images if p.rsplit('/',1)[-1]==wanted];assert len(matches)==1,matches
    address,path=matches[0];h=read(address,32);assert struct.unpack_from('<I',h)[0]==0xfeedfacf
    ncmds=struct.unpack_from('<I',h,16)[0];at=address+32;sections={};linkedit=None;function_data=None
    for _ in range(ncmds):
        cmd,size=struct.unpack('<II',read(at,8));assert size>=8
        if cmd==0x19:
            seg=read(at,72);nsects=struct.unpack_from('<I',seg,64)[0]
            if seg[8:24].split(b'\0')[0]==b'__LINKEDIT':
                va,vm,fo,fs=struct.unpack_from('<QQQQ',seg,24);linkedit=(va,fo,fs)
            for i in range(nsects):
                sec=read(at+72+i*80,80)
                name=sec[:16].split(b'\0')[0].decode();va,sz=struct.unpack_from('<QQ',sec,32)
                sections[name]=(va,sz)
        elif cmd==0x26:function_data=struct.unpack_from('<II',read(at,16),8)
        at+=size
    function_starts=[]
    if linkedit and function_data:
        va,fo,fs=linkedit;off,sz=function_data
        assert fo<=off<=off+sz<=fo+fs
        raw=read(va+off-fo,sz);assert len(raw)==sz
        current=address;delta=shift=0
        for b in raw:
            delta|=(b&127)<<shift
            if b&128:shift+=7;continue
            if not delta:break
            current+=delta;function_starts.append(current);delta=shift=0
    result=[];classes={}
    va,sz=sections.get('__objc_classlist',(0,0))
    for at in range(va,va+sz,8):
        cls=ptr(at);ro=ptr(cls+32)&~7;name=string(ptr(ro+24))
        if not name:continue
        classes[cls]=name;result+=methods(ptr(ro+32),name,'-')
        meta=ptr(cls);mro=ptr(meta+32)&~7;result+=methods(ptr(mro+32),name,'+')
    va,sz=sections.get('__objc_catlist',(0,0))
    for at in range(va,va+sz,8):
        cat=ptr(at);cls=ptr(cat+8);ro=ptr(cls+32)&~7
        name=classes.get(cls) or string(ptr(ro+24)) or '?'
        owner=name+'('+string(ptr(cat))+')'
        result+=methods(ptr(cat+16),owner,'-');result+=methods(ptr(cat+24),owner,'+')
    result.sort(key=lambda x:x['address']);output[wanted]={'image_address':address,'image_path':path,'methods':result,'function_starts':function_starts}
    print(wanted,len(result),'methods')
out=P/'userland-diagnostics/cache-objc-methods.json';out.write_text(json.dumps(output,indent=2)+'\n')
