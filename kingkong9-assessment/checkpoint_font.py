"""Generate a real, private-use bitmap console font on this Windows build host.

The upstream Linux host-check font is intentionally blank; never ship that
fixture as a phone console. Raster data is generated into the build directory.
"""
import hashlib,json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont

def build(output):
    font_path=Path('C:/Windows/Fonts/consola.ttf')
    font=ImageFont.truetype(str(font_path),13)
    assert font.getlength('M')<=8
    glyphs=[]
    sheet=Image.new('L',(16*8,6*16))
    for code in range(32,127):
        glyph=Image.new('L',(8,16))
        ImageDraw.Draw(glyph).text((0,0),chr(code),font=font,fill=255,stroke_width=0)
        glyph=glyph.point(lambda v:255 if v>=90 else 0)
        rows=[sum(1<<(7-x) for x in range(8) if glyph.getpixel((x,y))) for y in range(16)]
        assert code==32 or any(rows), ('blank glyph',code)
        glyphs.append(rows)
        sheet.paste(glyph,(((code-32)%16)*8,((code-32)//16)*16))
    assert len({tuple(g) for g in glyphs})==95
    header='/* Generated local Consolas bitmap, ASCII 32..126; MSB is left. */\n'
    header+='static const unsigned char checkpoint_font[95][16] = {\n'
    header+='\n'.join('    {'+','.join(f'0x{x:02x}' for x in g)+'},' for g in glyphs)+'\n};\n'
    (output/'checkpoint_font.h').write_text(header)
    sheet.resize((512,384),Image.Resampling.NEAREST).save(output/'font-preview.png')
    (output/'font-provenance.json').write_text(json.dumps({'source':str(font_path),
        'source_sha256':hashlib.sha256(font_path.read_bytes()).hexdigest(),
        'generated_glyphs':95,'empty_nonspace_glyphs':0},indent=2)+'\n')

if __name__=='__main__':
    import sys
    output=Path(sys.argv[1]); output.mkdir(parents=True,exist_ok=True)
    build(output)
