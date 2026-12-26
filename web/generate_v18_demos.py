"""Generate deterministic V18 procedural demonstration artwork (not AI-generated)."""
from __future__ import annotations
import base64
import io
import math
import sqlite3
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
from altron_web import graphics_studio as designs, visual_assets as assets


def make_source():
    w,h=1400,900
    image=Image.new('RGB',(w,h));pixels=image.load()
    for y in range(h):
        for x in range(w):
            p=x/w;v=y/h
            glow=max(0.0,1.0-math.sqrt(((p-.74)/.78)**2+((v-.42)/.83)**2))
            pixels[x,y]=(round(14+28*glow+14*v),round(36+71*glow+15*v),round(70+108*glow))
    dr=ImageDraw.Draw(image,'RGBA')
    for j in range(9):
        x=140+j*140
        dr.line([(x,70),(x-150,800)],fill=(150,234,240,45),width=2)
    for i in range(8):
        cx=200+i*170;cy=170+(i%3)*180
        dr.ellipse((cx-75,cy-75,cx+75,cy+75),outline=(166,238,252,145),width=4)
        dr.ellipse((cx-13,cy-13,cx+13,cy+13),fill=(255,193,105,210))
    return image


def run():
    root=Path(__file__).resolve().parent
    demo=root/'demo';demo.mkdir(exist_ok=True)
    art=make_source()
    art.save(demo/'V18_procedural_background.png',optimize=True)
    with tempfile.TemporaryDirectory(prefix='v18-demo-') as folder:
        environ={'ALTRON_DATA_DIR':str(Path(folder)/'private')}
        dbfile=Path(folder)/'demo.db'
        def conn():
            db=sqlite3.connect(dbfile)
            db.row_factory=sqlite3.Row
            return db
        with conn() as db:
            assets.install(db); designs.install(db)
            stream=io.BytesIO();art.save(stream,'PNG')
            uploaded=assets.register(db,image_base64=base64.b64encode(stream.getvalue()).decode(),title='Procedural tech background',
                                     license_type='owned',rights_checked=True,environ=environ)
            for name,spec in [
                ('V18_editorial_thumbnail.png',{'kind':'thumbnail','title':'AI CREATIVE WORKFLOWS','subtitle':'Plan • Design • Review','brand':'ALTRON','aspect':'16:9','palette':'midnight','layout':'editorial','overlay_opacity':0.65}),
                ('V18_split_graphic.png',{'kind':'thumbnail','title':'CREATE WITH CONFIDENCE','subtitle':'Use licensed assets and a consistent visual system','brand':'ALTRON','aspect':'1:1','palette':'ocean','layout':'split'}),
                ('V18_vertical_infographic.png',{'kind':'infographic','title':'Creative Checklist','subtitle':'Build better visuals','brand':'ALTRON','aspect':'9:16','palette':'violet','layout':'split','bullets':['Choose a clear goal','Use licensed media','Design for the audience','Check text readability','Review before publishing']})
            ]:
                spec.update({'rights_checked':True,'asset_id':uploaded['id']})
                created=designs.create(db,spec)
                db.commit()
                done=designs.process_one(conn,environ)
                assert done==created['id']
                output=designs.get_output(db,created['id'],environ)
                (demo/name).write_bytes(output.read_bytes())
                with Image.open(demo/name) as check:
                    check.verify()
                print(name,(demo/name).stat().st_size,'bytes')

if __name__=='__main__': run()
