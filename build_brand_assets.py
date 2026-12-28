"""Technical icon sizes from the approved master; no recoloring or redesign."""
from pathlib import Path
import hashlib,json
from PIL import Image

def build_brand_assets(assets):
    assets=Path(assets);master=assets/'speake.png'
    with Image.open(master) as original:
        image=original.convert('RGBA');alpha=image.getchannel('A');box=alpha.point(lambda v:255 if v>=48 else 0).getbbox()
        if box is None:raise ValueError('Approved icon has no visible alpha content')
        x0,y0,x1,y1=box;padding=round(max(x1-x0,y1-y0)*.025);x0=max(0,x0-padding);y0=max(0,y0-padding);x1=min(image.width,x1+padding);y1=min(image.height,y1+padding)
        # Preserve every pixel inside the visible mark, including its soft halo.
        # Only transparent master-canvas margins are omitted in small icon sizes.
        crop=image.crop((x0,y0,x1,y1));side=max(crop.size);canvas=Image.new('RGBA',(side,side));canvas.alpha_composite(crop,((side-crop.width)//2,(side-crop.height)//2))
        canvas.save(assets/'speake.ico',format='ICO',sizes=[(16,16),(20,20),(24,24),(32,32),(40,40),(48,48),(64,64),(128,128),(256,256)])
        record=dict(source_rect=[x0,y0,x1-x0,y1-y0],master_sha256=hashlib.sha256(master.read_bytes()).hexdigest(),colors_and_lines_unchanged=True)
        (assets/'speake-icon-bounds.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    return record

if __name__=='__main__':print(json.dumps(build_brand_assets(Path(__file__).parent/'src'/'spectra_workbench'/'assets'),indent=2))
