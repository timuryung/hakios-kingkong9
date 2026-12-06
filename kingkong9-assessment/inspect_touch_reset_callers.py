"""Read reset-delay call sites from the captured stock touch driver."""
import runpy,sys,struct
from pathlib import Path
P=Path(__file__).resolve().parent
sys.argv=[str(P/'inspect_touch_module.py'),'fts_reset_proc']
n=runpy.run_path(sys.argv[0]);lines=[]
sites={(section,offset) for (section,offset),rel in n['relocations'].items() if rel[0]=='fts_reset_proc'}
target_section,target_offset,_=n['symbols']['fts_reset_proc']
for section in n['sections']:
    if section[1]!=4:continue
    symbols=n['content'](n['sections'][section[6]])
    for offset,info,addend in struct.iter_unpack('<QQq',n['content'](section)):
        if (info&0xffffffff)!=283:continue
        name,kind,other,shndx,value,size=struct.unpack_from('<IBBHQQ',symbols,(info>>32)*24)
        if shndx==target_section and value+addend==target_offset:sites.add((section[7],offset))
for ins in n['c'].disasm(n['content'](n['sections'][target_section]),0):
    if ins.mnemonic=='bl' and int(ins.op_str.lstrip('#'),0)==target_offset:
        sites.add((target_section,ins.address))
for section,offset in sorted(sites):
    owners=[name for name,(s,v,size) in n['symbols'].items() if s==section and v<=offset<v+size]
    lines.append(f'Call at {offset:#x}, owners={owners}')
    data=n['content'](n['sections'][section])
    for ins in n['c'].disasm(data[max(0,offset-24):offset+4],max(0,offset-24)):
        lines.append(f'{ins.address:08x}: {ins.mnemonic} {ins.op_str}')
out='\n'.join(lines)+'\n'
(P/'touch-bringup/reset-call-sites.txt').write_text(out)
print(out)
