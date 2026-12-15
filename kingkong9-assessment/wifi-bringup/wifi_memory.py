"""Reserve non-overlapping memory for a future MT6789 loader-to-XNU handoff.
This only derives the layout. It never mutates the source image or phone."""
import argparse
import json
import struct
from pathlib import Path

PAGE=16384
EMI=(0x7e000000,0x500000)
WLAN=(0xbf000000,0x600000)

def align(x):
    return (x+PAGE-1)&-PAGE

def require(ok,what):
    if not ok:
        raise ValueError(what)

def reserve(cfg,flat):
    base=cfg['XNU_PHYS_BASE']
    limit=base+cfg['XNU_MEMORY_SIZE']
    require((base,limit)==(0x200000000,0x300000000),'Unexpected XNU window')
    require(len(flat)==cfg['XNU_FLAT_SIZE'],'Wrong flat image')
    ba=cfg['XNU_BOOT_ARGS']-cfg['XNU_FLAT_DEST']
    require(0<=ba<=len(flat)-736,'Missing boot_args')
    phys,memsize,top=struct.unpack_from('<QQQ',flat,ba+16)
    require((phys,memsize)==(base,limit-base) and top%PAGE==0,'XNU boot_args mismatch')
    occupied=[
        ('kernel',cfg['XNU_FLAT_DEST'],len(flat)),
        ('system',cfg['PROBE_UFS_SYSTEM_DEST'],cfg['PROBE_UFS_SYSTEM_BYTES']),
        ('helper',cfg['PROBE_UFS_BULK_DEST'],cfg['PROBE_UFS_BULK_BYTES']),
        ('framebuffer backup',cfg['PROBE_XNU_FB_BACKUP'],cfg['PROBE_XNU_FB_BYTES'])]
    end=base
    for name,addr,size in occupied:
        require(end<=addr and addr%4096==0 and 0<size<=limit-addr,'Invalid '+name+' window')
        end=addr+size
    require(align(end)==top,'Original reservation differs from framebuffer end')
    # Reserve both entire regions plus an unmapped-by-the-driver guard page
    # before each and after the last. XNU must never allocate these backups.
    emi=top+PAGE
    wlan=emi+EMI[1]+PAGE
    newtop=wlan+WLAN[1]+PAGE
    require(newtop<=limit and newtop<=0xffffffffffffffff,'Wi-Fi backup outside XNU window')
    require(EMI[0]+EMI[1]<=WLAN[0] and WLAN[0]+WLAN[1]<=base,'Radio overlaps XNU')
    return dict(PROBE_WIFI_FW_BACKUP=emi,PROBE_WIFI_FW_BACKUP_BYTES=EMI[1],
                PROBE_WIFI_DMA_BACKUP=wlan,PROBE_WIFI_DMA_BACKUP_BYTES=WLAN[1],
                original_top=top,top_of_kernel_data=newtop,remaining=limit-newtop)

def apply_to_private_copy(cfg,flat):
    layout=reserve(cfg,flat)
    out=bytearray(flat)
    ba=cfg['XNU_BOOT_ARGS']-cfg['XNU_FLAT_DEST']
    struct.pack_into('<Q',out,ba+32,layout['top_of_kernel_data'])
    return layout,out

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('build',type=Path)
    folder=parser.parse_args().build
    cfg=json.loads((folder/'build-verification.json').read_text())['config']
    flat=(folder/'xnu-flat.bin').read_bytes()
    result,copy=apply_to_private_copy(cfg,flat)
    pos=cfg['XNU_BOOT_ARGS']-cfg['XNU_FLAT_DEST']+32
    assert flat[:pos]==copy[:pos] and flat[pos+8:]==copy[pos+8:]
    assert struct.unpack_from('<Q',copy,pos)[0]==result['top_of_kernel_data']
    for k,v in (('PROBE_UFS_SYSTEM_BYTES',0x100000000),('PROBE_UFS_BULK_DEST',0x208000000),
                ('PROBE_XNU_FB_BACKUP',0x208600000),('XNU_BOOT_ARGS',0),('XNU_MEMORY_SIZE',1)):
        try: reserve(dict(cfg,**{k:v}),flat)
        except ValueError: pass
        else: raise AssertionError(k)
    print(json.dumps(result,indent=2))
