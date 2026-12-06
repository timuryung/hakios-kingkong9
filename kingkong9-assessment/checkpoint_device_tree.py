"""Minimal Apple-format tree for headless, single-core kernel checkpoints.
Only measured GIC ranges are described. No peripheral drivers are enabled.
The loader fills timer frequencies from CNTFRQ_EL0 on each boot.
"""
import secrets,struct,zlib


def empty_nvram_image():
    """Volatile CHRP bank, matching loader/mtkloader.c; never device NVRAM."""
    image=bytearray(0x2000)
    def header(offset,signature,size,name):
        h=bytearray(struct.pack('<BBH12s',signature,0,size//16,name))
        checksum=sum(h)
        while checksum>0xff:
            checksum=(checksum&0xff)+(checksum>>8)
        h[1]=checksum
        image[offset:offset+16]=h
    header(0,0x5a,0x20,b'nvram')
    header(0x20,0x70,len(image)-0x20,b'common')
    struct.pack_into('<I',image,20,1)
    struct.pack_into('<I',image,16,zlib.adler32(image[20:]))
    return bytes(image)

def build(nodes,base,memory_size,ramdisk=None,ramdisk1=None,display=False,watchdog=False,wifi_mac=None,keys=False,ft_probe=False,gpu=False):
    u32=lambda n:struct.pack('<I',n)
    u64=lambda n:struct.pack('<Q',n)
    string=lambda s:s.encode()+b'\0'
    assert int.from_bytes(nodes['/cpus/cpu@000']['reg'],'big')==0
    assert nodes['/psci']['method']==b'smc\0'
    gic=[props for props in nodes.values() if props.get('compatible')==b'arm,gic-v3\0']
    assert len(gic)==1 and len(gic[0]['reg'])==32
    dist,dist_size,redist,redist_size=struct.unpack('>QQQQ',gic[0]['reg'])
    io_base=min(dist,redist); io_end=max(dist+dist_size,redist+redist_size)
    def node(name,properties=None,children=()):
        return ({'name':string(name),**(properties or {})},children)
    memory_map={}
    if ramdisk is not None:
        address,size=ramdisk
        assert size>0 and address%4096==0 and base<=address<address+size<=base+memory_size
        memory_map['RAMDisk']=struct.pack('<QQ',address,size)
    if ramdisk1 is not None:
        assert ramdisk is not None
        address,size=ramdisk1
        assert size>0 and address%4096==0 and base<=address<address+size<=base+memory_size
        assert address+size<=ramdisk[0] or ramdisk[0]+ramdisk[1]<=address
        memory_map['RAMDisk1']=struct.pack('<QQ',address,size)
    # Virtual canvas matches MiniIOMobileFramebuffer's 375x812 points at 3x.
    # These are UI metadata, not physical panel dimensions or MMIO addresses.
    display_chosen={'display-scale':u32(3),'display-rotation':u32(0)} if display else {}
    if gpu:
        props=nodes['/soc/mali@13000000']
        assert b'arm,mali-valhall\0' in props['compatible']
        assert struct.unpack('>QQ',props['reg'])==(0x13000000,0x4000)
        display_chosen['kingkong9-gpu']=struct.pack('<6Q',0x13000000,0x4000,0x90930010,5,0x2830,1)
    if wifi_mac is not None:
        assert isinstance(wifi_mac,bytes) and len(wifi_mac)==6
        assert not wifi_mac[0]&1 and wifi_mac not in (bytes(6),b'\xff'*6)
        # MobileGestalt reads this before waiting for IONetworkController.
        # This is captured Android identity metadata, not a Wi-Fi driver.
        display_chosen['mac-address-wifi0']=wifi_mac
    if keys:
        kp=nodes['/soc/kp@10010000'];pw=nodes['/soc/pwrap@10026000']
        assert kp['compatible']==b'mediatek,kp\0' and pw['compatible']==b'mediatek,mt6789-pwrap\0'
        assert struct.unpack('>QQ',kp['reg'])==(0x10010000,0x1000)
        assert struct.unpack('>QQ',pw['reg'])==(0x10026000,0x1000)
        assert int.from_bytes(kp['mediatek,hw-init-map'][:4],'big')==115
        pmic='/soc/pwrap@10026000/mt6366/mt6366keys/'
        assert int.from_bytes(nodes[pmic+'power']['linux,keycodes'],'big')==116
        assert int.from_bytes(nodes[pmic+'home']['linux,keycodes'],'big')==114
        display_chosen['kingkong9-keys']=struct.pack('<QQQQ',0x10010000,0x1000,0x10026000,0x1000)
    if ft_probe:
        pin=nodes['/soc/pinctrl'];ft=nodes['/soc/i2c@11e00000/focaltech@38']
        assert pin['compatible']==b'mediatek,mt6789-pinctrl\0'
        banks=list(struct.iter_unpack('>QQ',pin['reg']))
        assert banks[0]==(0x10005000,0x1000) and banks[4]==(0x11e20000,0x1000)
        assert pin['reg-names'].split(b'\0')[4]==b'iocfg_lm'
        assert ft['compatible']==b'focaltech,fts\0' and int.from_bytes(ft['reg'],'big')==0x38
        assert struct.unpack('>III',ft['focaltech,reset-gpio'])[1:]==(152,0)
        assert struct.unpack('>III',ft['focaltech,irq-gpio'])[1:]==(9,0)
        display_chosen['kingkong9-ft-probe']=struct.pack('<QQQQ',*banks[0],*banks[4])
    if watchdog:
        wdt=nodes['/soc/watchdog@10007000']
        assert b'mediatek,mt6589-wdt\0' in wdt['compatible']
        assert struct.unpack('>QQ',wdt['reg'])==(0x10007000,0x100)
        display_chosen['kingkong9-watchdog']=struct.pack('<QQ',0x10007000,0x100)
    display_nodes=[node('product',{'artwork-scale-factor':u32(3),
        'artwork-device-subtype':u32(2436),'artwork-device-idiom':string('phone'),
        'artwork-display-gamut':string('sRGB')})] if display else []
    tree=node('device-tree',{'model':string('CUBOT KINGKONG 9'),
        'compatible':string('mediatek,mt6789'),'target-type':string('kingkong9'),
        '#address-cells':u32(2),'#size-cells':u32(2)},[
        node('chosen',{'darwin-board':string('kingkong9'),'random-seed':secrets.token_bytes(64),
            'dram-base':u64(base),'dram-size':u64(memory_size),'debug-enabled':u32(1),**display_chosen,
            'firmware-version':string('KINGKONG9 XNU checkpoint loader'),
            'psci-method':nodes['/psci']['method'],
            'nvram-bank-size':u32(0x2000),'nvram-bank-count':u32(1),
            'nvram-current-bank':u32(0),'nvram-proxy-data':empty_nvram_image()},[node('memory-map',memory_map)]),
        node('cpus',{},[node('cpu0',{'device_type':string('cpu'),'state':string('running'),
            'reg':u32(0),'cpu-id':u32(0),'timebase-frequency':u64(0),
            'fixed-frequency':u64(0),'small-core':u32(1)})]),
        node('arm-io',{'device_type':string('mt6789'),'ranges':struct.pack('<QQQ',0,io_base,io_end-io_base),
            '#address-cells':u32(2),'#size-cells':u32(2)},[
            node('gic',{'compatible':string('arm,gic-v3'),'device_type':string('interrupt-controller'),
                'reg':struct.pack('<QQQQ',dist-io_base,dist_size,redist-io_base,redist_size)})]),
        node('defaults',{'kern.vm_compressor':u32(2)}),node('options'),*display_nodes])
    data=bytearray(); offsets={}
    def emit(n,path=''):
        props,children=n; name=props['name'][:-1].decode()
        path=path+'/'+name
        data.extend(struct.pack('<II',len(props),len(children)))
        for key,value in props.items():
            key_bytes=key.encode(); assert len(key_bytes)<32
            data.extend(key_bytes+bytes(32-len(key_bytes))+u32(len(value)))
            offsets[path+'/'+key]=len(data)
            data.extend(value); data.extend(bytes((-len(value))%4))
        for child in children: emit(child,path)
    emit(tree)
    assert len(data)<0x4000
    return bytes(data),offsets,{'source':'captured live FDT','gic':[dist,dist_size,redist,redist_size],
        'cpus':1,'timer_frequency':'filled from CNTFRQ_EL0 by loader','peripheral_features':[],
        'virtual_display':{'width':1125,'height':2436,'scale':3,'gamut':'sRGB','rotation':0} if display else None,
        'kernel_watchdog_reload_only':watchdog,
        'wifi_identity_from_android':wifi_mac is not None,
        'native_buttons_described':keys,
        'native_ft_id_probe_described':ft_probe,
        'nvram':'empty 8 KiB CHRP bank in RAM; no persistent storage access','ramdisk':ramdisk,'ramdisk1':ramdisk1}
