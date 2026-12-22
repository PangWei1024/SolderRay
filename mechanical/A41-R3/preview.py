from pathlib import Path
from base64 import b64encode
import json
root=Path(__file__).parent
frames=['data:image/png;base64,'+b64encode((root/f'view{i}.png').read_bytes()).decode() for i in range(24)]
(root/'preview.html').write_text("""<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>SolderRay A41 R3</title>
<style>body{background:#edf2f6;color:#193b56;text-align:center;font:16px system-ui;margin:3vh auto}h1{font-size:22px}img{display:block;margin:auto;max-width:100%;max-height:68vh;cursor:grab;touch-action:none}input{width:min(55vw,420px);accent-color:teal}button{background:#193b56;color:white;padding:9px 16px;border:none;border-radius:8px}p{color:#406076}</style>
<h1>SolderRay　/　A41 振镜挂架　R3</h1><p>左右拖动查看各面 · 红箭头仅示意入射和出射方向，镜面位置待实测</p>
<img id="model" draggable=false alt="振镜挂架"><button onclick="show(n-1)">◀</button> <input aria-label="视角" id="angle" type=range min=0 max=23 oninput="show(+this.value)"> <button onclick="show(n+1)">▶</button><p id="label"></p>
<script>const frames="""+json.dumps(frames)+""";let n,x,start;
const img=document.querySelector('img');
function show(k){n=(k%24+24)%24;img.src=frames[n];document.querySelector('input').value=n;document.querySelector('#label').textContent='视角 '+(n+1)+' / 24　·　'+n*15+'°'}
img.onpointerdown=e=>{img.setPointerCapture(e.pointerId);x=e.clientX;start=n};
img.onpointermove=e=>{if(img.hasPointerCapture(e.pointerId))show(start+Math.round((x-e.clientX)/16))};
show(3)</script></html>""",encoding='utf8')
