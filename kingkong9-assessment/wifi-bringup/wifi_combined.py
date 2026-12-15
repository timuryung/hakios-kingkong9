"""Offline layout/link test for the KK9 display + WLAN handoff.
Takes a bounded UI fixture and a verified capability checkpoint. Does not
package, persist, or install a boot image. No device access.
"""
from pathlib import Path
import argparse,struct,hashlib,json,tempfile,subprocess,gzip
from wifi_memory import reserve,apply_to_private_copy,require,align

def dt_mailbox(dt):
    """Validate the original flat DT and reserve one property on /chosen."""
    choices=[]
    def visit(at,parent,depth):
        require(depth<24 and at+8<=len(dt),'Invalid DT node')
        node=at
        props,kids=struct.unpack_from('<II',dt,at)
        require(1<=props<=512 and kids<=512,'Invalid DT counts')
        at+=8
        fields={}
        for i in range(props):
            require(at+36<=len(dt),'Truncated DT')
            k,n=struct.unpack_from('<32sI',dt,at)
            at+=36
            name=k.rstrip(b'\0')
            require(name and name not in fields and at+n<=len(dt),'Invalid DT field')
            fields[name]=dt[at:at+n]
            at+=(n+3)&~3
        path=parent+b'/'+fields[b'name'].rstrip(b'\0')
        if path==b'/device-tree/chosen':
            require(fields.get(b'darwin-board')==b'kingkong9\0','Board mismatch')
            mac=fields.get(b'mac-address-wifi0',b'')
            require(len(mac)==6 and not mac[0]&1 and any(mac),'Missing device-specific Wi-Fi address')
            require(b'kingkong9-wlan' not in fields,'Duplicate handoff')
            choices.append((node,props,at))
        for _ in range(kids):at=visit(at,path,depth+1)
        return at
    require(visit(0,b'',0)==len(dt) and len(choices)==1,'Invalid DT')
    node,props,at=choices[0]
    buf=bytearray(dt)
    struct.pack_into('<I',buf,node,props+1)
    buf[at:at]=struct.pack('<32sI64s',b'kingkong9-wlan',64,b'')
    return buf,at

def with_kernel(cfg,flat,k,symbols=None):
    """Replace the UI fixture kernel in RAM, preserving its two metadata pages."""
    magic,cpu,_,_,ncmds,size,_,_=struct.unpack_from('<8I',k)
    require(magic==0xfeedfacf and cpu==0x100000c and size+32<=len(k),'Invalid arm64 kernel')
    seg=[];entry=table=None;at=32
    for _ in range(ncmds):
        cmd,n=struct.unpack_from('<II',k,at)
        require(n>=8 and at+n<=32+size,'Mach-O command bounds')
        if cmd==25:
            va,mem,src,count,_,prot=struct.unpack_from('<QQQQII',k,at+24)
            require(mem>=count and src+count<=len(k),'Segment size')
            if mem:seg.append((va,mem,src,count,prot))
        if cmd==2:table=struct.unpack_from('<IIII',k,at+8)
        if cmd==5:entry=struct.unpack_from('<Q',k,at+16+32*8)[0]
        at+=n
    require(at==32+size and entry and table and seg,'Missing kernel metadata')
    seg.sort()
    require(all(a[0]+a[1]<=b[0] for a,b in zip(seg,seg[1:])),'Segment overlap')
    require(any(a<=entry<a+n and prot&4 for a,_,_,n,prot in seg),'No executable entry')
    lo=seg[0][0]
    top=align(seg[-1][0]+seg[-1][1])
    phys=lambda v:v-cfg['XNU_VIRT_BASE']+cfg['XNU_PHYS_BASE']
    require(phys(lo)==cfg['XNU_FLAT_DEST'] and phys(top)+32768<=cfg['PROBE_UFS_SYSTEM_DEST'],'Kernel placement')
    sym,ns,strings,length=table
    require(sym+16*ns<=len(k) and strings+length<=len(k),'Symbol bounds')
    wanted={b'_loader_stub_slot',b'_kk9_wlan_thread',b'_mtk_wifi_adopt_mt6789',b'_mtk_wifi_start'}
    found={}
    for j in range(ns):
        off,typ,sect,_,v=struct.unpack_from('<IBBHQ',k,sym+16*j)
        require(off<length,'Symbol offset')
        name=k[strings+off:k.index(b'\0',strings+off,strings+length)]
        if name in wanted and sect and lo<=v<top:found[name]=v
        if symbols is not None and name in (b'_gic_checkpoint_wait_irq',b'_loader_log',b'_loader_log_len',
                b'_loader_stub_slot',b'_rtclock_intr',b'_sleh_irq',b'_start_first_cpu'):
            symbols[name.decode()]=v
    require(set(found)==wanted,'Missing KK9 Wi-Fi symbols')
    buf=bytearray(top-lo)
    for va,mem,src,count,prot in seg:buf[va-lo:va-lo+count]=k[src:src+count]
    slot=found[b'_loader_stub_slot']
    require(buf[slot-lo:slot-lo+8]==b'XNULDRST','Return slot missing')
    require(cfg['XNU_BOOT_ARGS']==cfg['XNU_DEVICE_TREE']+16384 and
            cfg['XNU_FLAT_DEST']+len(flat)==cfg['XNU_BOOT_ARGS']+16384,'Unexpected metadata pages')
    delta=phys(top)-cfg['XNU_DEVICE_TREE']
    buf.extend(flat[-32768:])
    struct.pack_into('<Q',buf,len(buf)-16384+96,top)
    new=dict(cfg,XNU_ENTRY=phys(entry),XNU_STUB_SLOT=phys(slot),XNU_FLAT_SIZE=len(buf))
    for key in ('XNU_DEVICE_TREE','XNU_BOOT_ARGS','XNU_DT_TIMEBASE','XNU_DT_FIXED_FREQ'):
        new[key]+=delta
    return new,bytes(buf)

def compose(cfg,flat,cap,radio,step=15):
    require(step in (14,15,16) and cfg['PROBE_CHECKPOINT']==54,'Invalid runtime')
    layout,buf=apply_to_private_copy(cfg,flat)
    dest=cfg['XNU_FLAT_DEST']
    ba=cfg['XNU_BOOT_ARGS']-dest
    start=cfg['XNU_DEVICE_TREE']-dest
    size=cfg['XNU_DEVICE_TREE_SIZE']
    dt_va,dt_size=struct.unpack_from('<QI',buf,ba+96)
    require(dt_va-cfg['XNU_VIRT_BASE']+cfg['XNU_PHYS_BASE']==cfg['XNU_DEVICE_TREE'] and
            dt_size==size and 0<=start<start+size<=ba,'Bad boot-args DT reference')
    dt,where=dt_mailbox(bytes(buf[start:start+size]))
    require(start+len(dt)<=ba and not any(buf[start+size:start+len(dt)]),'No tree space')
    buf[start:start+len(dt)]=dt
    struct.pack_into('<I',buf,ba+104,len(dt))
    cmd=bytes(buf[ba+108:ba+716]).split(b'\0',1)[0]
    require(b'cpus=1' in cmd.split() and b'kk9_wlan' not in cmd and b'connsys_step' not in cmd,'Wrong boot arguments')
    pieces=cmd.split()
    timing=[v for v in pieces if v.startswith(b'loader_return_after=')]
    require(len(timing)==1 and b'kk9_wdt_pet=1' in pieces,'Missing return timer or watchdog')
    pieces[pieces.index(timing[0])]=b'loader_return_after=180'
    cmd=b' '.join(pieces)+b' kk9_wlan='+str(step).encode()
    require(len(cmd)<608,'Command line overflow')
    buf[ba+108:ba+716]=cmd.ljust(608,b'\0')
    merged=dict(cfg)
    require(cfg['PROBE_UFS_AREA']==0x40028000 and cfg.get('PROBE_UFS_COLD_READ')==1,
            'Unknown storage DMA layout')
    # The combined loader has extra state. Keep one page before the
    # 12 KiB UFS scratch area and a further page before Android at +0x40000.
    merged['PROBE_UFS_AREA']=0x40038000
    for k in ('XNU_DT_TIMEBASE','XNU_DT_FIXED_FREQ'):
        offset=cfg[k]-cfg['XNU_DEVICE_TREE']
        require(where<=offset<=size-8,'Unexpected clock DT position')
        merged[k]+=len(dt)-size
    merged.update({k:v for k,v in cap.items() if k.startswith('PROBE_WIFI_')})
    merged.update({k:v for k,v in layout.items() if k.startswith('PROBE_WIFI_')})
    merged.update(PROBE_WIFI_HANDOFF_DT=cfg['XNU_DEVICE_TREE']+where+36,
                  XNU_DEVICE_TREE_SIZE=len(dt),PROBE_WIFI_XNU_HANDOFF=1)
    require('PROBE_WIFI_WLAN_LISTEN' not in merged and cap.get('PROBE_WIFI_WLAN_CAPABILITY')==1,
            'Use the capability fixture, never the listener')
    for key,n in [('PROBE_WIFI_FW_SOURCE',cap['PROBE_WIFI_FW_BYTES']),('PROBE_WIFI_DL_SOURCE',697680)]:
        at=cap[key]-cap['XNU_FLAT_DEST']
        require(0<=at<=len(radio)-n and len(radio)==cap['XNU_FLAT_SIZE'],'Truncated firmware source')
        merged[key]=dest+len(buf)
        buf.extend(radio[at:at+n])
        buf.extend(bytes(align(len(buf))-len(buf)))
    merged['XNU_FLAT_SIZE']=len(buf)
    require(dest+len(buf)<=cfg['PROBE_UFS_SYSTEM_DEST'],'Firmware overlaps system')
    reserve_input=dict(merged)
    temp=bytearray(buf)
    struct.pack_into('<Q',temp,ba+32,layout['original_top'])
    require(reserve(reserve_input,temp)==layout,'Reservation moved')
    return merged,buf

def link(cfg,src,ui,save=None):
    def linux(p):return '/mnt/'+p.drive[0].lower()+p.as_posix()[2:] if p.drive else p.as_posix()
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
        out=Path(tmp)
        (out/'checkpoint_font.h').write_bytes((ui/'checkpoint_font.h').read_bytes())
        (out/'checkpoint_config.h').write_text(''.join(f'#define {k} {v:#x}ULL\n' for k,v in cfg.items()))
        subprocess.run((['wsl','-e'] if out.drive else [])+['bash','-ec',"""
cd "$1"
clang --target=aarch64-linux-gnu -c "$2/xnu_probe_start.S" -o start.o
clang --target=aarch64-linux-gnu -ffreestanding -nostdlib -fno-builtin -fno-stack-protector -mgeneral-regs-only -mstrict-align -Os -Wall -Wextra -Werror -I. -c "$2/xnu_probe.c" -o probe.o
ld.lld --defsym=KERNEL_LOAD=0x40000000 --defsym=TEXT_OFFSET=0 -T "$2/link.ld" start.o probe.o -o probe.elf
ld.lld --defsym=KERNEL_LOAD=0x40000000 --defsym=TEXT_OFFSET=0 -T "$2/link.ld" --oformat=binary start.o probe.o -o probe.bin
llvm-nm probe.elf > symbols
""",'test',linux(out),linux(src.resolve())],check=True)
        sym=(out/'symbols').read_text()
        addresses={line.split()[2]:int(line.split()[0],16) for line in sym.splitlines() if len(line.split())==3}
        require(addresses['_start']==0x40000000 and addresses['__loader_end']+4096<=cfg['PROBE_UFS_AREA']
                and cfg['PROBE_UFS_AREA']+16384<=addresses['_start']+0x40000,'UFS scratch overlap')
        print('Loader end',hex(addresses['__loader_end']),'UFS scratch',hex(cfg['PROBE_UFS_AREA']))
        for name in ('kk9_enter','probe_returned','kk9_finish','kk9_saved_sp'):
            require(' '+name+'\n' in sym,'Missing '+name)
        if save:
            for name in ('probe.elf','probe.bin','checkpoint_config.h','checkpoint_font.h'):
                (save/name).write_bytes((out/name).read_bytes())
            (save/'loader-symbols.txt').write_text(sym)
        return (out/'probe.bin').read_bytes()

def capacity(ui,loader,flat):
    """Measure a compressed trial in memory without emitting an installable image."""
    info=json.loads((ui/'build-verification.json').read_text())
    image=(ui/'boot-a-checkpoint.img').read_bytes()
    require(len(image)==64<<20 and hashlib.sha256(image).hexdigest()==info['image_sha256'],
            'UI image mismatch')
    require(image[:8]==b'ANDROID!' and struct.unpack_from('<I',image,40)[0]==4,'Expected Android v4')
    n,ramdisk=struct.unpack_from('<II',image,8)
    old=gzip.decompress(image[4096:4096+n])
    orig,off=struct.unpack_from('<QQ',old,40)
    require(0<orig<=off-0x40000 and off==info['payload_offset'],'Invalid Android placement')
    require(old[8:16]==loader[8:16] and len(loader)<0x40000,'Loader text placement')
    require(old[off:off+64]==(ui/'chain.bin').read_bytes().ljust(64,b'\0'),'Android stub mismatch')
    trial=bytearray(loader.ljust(0x40000,b'\0'))+old[0x40000:off+64]+flat
    span=max(struct.unpack_from('<Q',old,16)[0],(len(trial)+0xfffff)&~0xfffff)
    struct.pack_into('<Q',trial,16,span)
    struct.pack_into('<QQ',trial,40,orig,off)
    require(trial[0x40000:off+64]==old[0x40000:off+64],'Android changed')
    require(0x40000000+span<=info['config']['PROBE_CONSOLE'],'Trial overlaps pstore')
    page=lambda v:(v+4095)&~4095
    gz=gzip.compress(trial,9,mtime=0)
    used=4096+page(len(gz))+page(ramdisk)
    require(used<48<<20,'Packed kernel overlaps APFS carrier')
    require(gzip.decompress(gz)==trial,'Compression verification')
    print('PASS: compressed kernel and ramdisk leave', (48<<20)-used,'bytes before carrier')
    return bytes(trial)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('ui',type=Path)
    ap.add_argument('radio',type=Path)
    ap.add_argument('loader',type=Path)
    ap.add_argument('--kernel',type=Path)
    ap.add_argument('--capacity',action='store_true')
    args=ap.parse_args()
    def fixture(p):
        return json.loads((p/'build-verification.json').read_text())['config'],(p/'xnu-flat.bin').read_bytes()
    cfg,flat=fixture(args.ui)
    if args.kernel:cfg,flat=with_kernel(cfg,flat,args.kernel.read_bytes())
    cap,radio=fixture(args.radio)
    status=json.loads((args.radio/'device-test-state.json').read_text())
    require(status['wifi_capability_verified'] and status['normal_rooted_a_restored'],'Capability test required')
    log=(args.radio/'device-console-ramoops.txt').read_bytes()
    result=json.loads((args.radio/'wifi-capability-result.json').read_text())
    require(result['complete'] and result['log_sha256']==hashlib.sha256(log).hexdigest(),'Native reply required')
    merged,buf=compose(cfg,flat,cap,radio)
    loader=link(merged,args.loader,args.ui)
    if args.capacity:capacity(args.ui,loader,buf)
    print('PASS: combined offline layout and loader link, remaining gap before system',
          merged['PROBE_UFS_SYSTEM_DEST']-merged['XNU_FLAT_DEST']-len(buf),'bytes')
