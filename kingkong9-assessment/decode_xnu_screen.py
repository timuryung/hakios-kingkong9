"""Decode the loader's bounded RGB565 scanout sample without embellishment."""
import argparse,json,re,sys
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'.tools/probe-tests'))
from PIL import Image
ap=argparse.ArgumentParser();ap.add_argument('directory',type=Path);ap.add_argument('--log',default='device-console-ramoops.txt');args=ap.parse_args()
raw=(args.directory/args.log).read_bytes()
m=re.search(rb'XNU_SCREEN_RGB565_BEGIN (\d+) (\d+) step12\r?\n([0-9a-f\r\n]+)XNU_SCREEN_RGB565_END',raw)
assert m,'No complete framebuffer sample in log'
w,h=map(int,m.groups()[:2]);assert (w,h)==(90,201)
pixels=bytes.fromhex(m[3].decode());assert len(pixels)==w*h*2
rgb=[]
for i in range(0,len(pixels),2):
    v=int.from_bytes(pixels[i:i+2],'big')
    rgb.append(((v>>11)*255//31,((v>>5)&63)*255//63,(v&31)*255//31))
im=Image.new('RGB',(w,h));im.putdata(rgb);im.save(args.directory/'xnu-screen-sample.png')
report={'source_log':args.log,'source':'actual framebuffer sampled before restoration',
    'width':w,'height':h,'sample_stride_pixels':12,'pixel_format':'RGB565',
    'unique_colors':len(set(rgb)),'synthetic_or_reconstructed_ui':False}
(args.directory/'xnu-screen-sample.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
