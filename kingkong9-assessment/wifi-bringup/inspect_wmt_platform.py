"""Check MT6789 options against the captured phone module, without phone I/O."""
from pathlib import Path
import subprocess,re,json,hashlib
p=Path(__file__).resolve().parent
module=p/'android-20261206T125726Z/firmware/wmt_drv.ko'
s=str(module).replace('\\','/');path='/mnt/'+s[0].lower()+s[2:]
def run(*args):return subprocess.check_output(['wsl','-e',*args,path],timeout=60).decode()
header=(p/'reference-mt6789/mtk_wcn_consys_hw.h').read_text()
body=header.split('typedef struct _WMT_CONSYS_IC_OPS_ {',1)[1].split('CONSYS_IC_GET_OPTIONS consys_ic_get_options;',1)[0]
fields=re.findall(r'^\s*\w+\s+(\w+)\s*;',body,re.M)
offset=8*len(fields)
symbols=run('llvm-nm')
table=int(re.search(r'^([0-9a-f]+) D consys_ic_ops_mt6789$',symbols,re.M)[1],16)
relocs=run('llvm-readelf','--relocations').split("Relocation section '.rela.data.__cfi_jt_init_module'",1)[1].split('Relocation section',1)[0]
match=re.search(r'^'+f'{table+offset:016x}'+r'\s+.*\.text \+ ([0-9a-f]+)$',relocs,re.M)
assert match,hex(offset)
jump=int(match[1],16)
assert re.search(r'^'+f'{jump:016x}'+r' T consys_get_options.cfi_jt$',symbols,re.M)
address=int(re.search(r'^([0-9a-f]+) t consys_get_options$',symbols,re.M)[1],16)
disasm=run('llvm-objdump','-d','--start-address='+hex(address),'--stop-address='+hex(address+20))
lo=int(re.search(r'mov\s+w0, #0x([0-9a-f]+)',disasm)[1],16)
hi=int(re.search(r'movk\s+w0, #0x([0-9a-f]+), lsl #16',disasm)[1],16)
actual=lo|(hi<<16)
source=(p/'reference-mt6789/mt6789.c').read_text().split('UINT64 options =',1)[1].split('return options;',1)[0]
options=re.findall(r'OPT_\w+',source)
values={name:1<<int(bit) for name,bit in re.findall(r'#define (OPT_\w+)\s+\(0x1 << (\d+)\)',header)}
expected=sum(values[name] for name in options)
assert actual==expected==0x7080ca8
cfg_path=p/'android-20261206T125726Z/firmware/WMT_SOC.cfg'
config={k:int(v) for k,v in re.findall(r'^(\w+)=(\d+)$',cfg_path.read_text(),re.M)}
out=dict(module_sha256=hashlib.sha256(module.read_bytes()).hexdigest(),
    table_address=hex(table),options_field_offset=hex(offset),options_relocation=match[0],
    function_address=hex(address),value=hex(actual),options=options,phone_config=config,
    cfg_sha256=hashlib.sha256(cfg_path.read_bytes()).hexdigest(),
    native_commands_sent=False)
(p/'wmt-platform-options.json').write_text(json.dumps(out,indent=2)+'\n')
(p/'wmt-options-disassembly.txt').write_text(disasm)
print(json.dumps(out,indent=2))
