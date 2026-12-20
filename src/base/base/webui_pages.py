"""WebUI HTML pages. Inline CSS/JS, no CDN — works offline on LAN."""

CSS = """body{font-family:system-ui,sans-serif;margin:0;background:#111;color:#eee}
header{background:#1d1d2b;padding:10px 16px}header a{color:#8cf;margin-right:14px}
main{padding:14px;max-width:1100px;margin:auto}.card{background:#1c1c26;border:1px solid #333;
border-radius:10px;padding:12px;margin:10px 0}.warn{color:#fb6}button{background:#2b4c7e;color:#fff;
border:0;border-radius:8px;padding:10px 14px;margin:3px;cursor:pointer;touch-action:none}
button:active{background:#3d6cb0}.stop{background:#a33}pre{background:#000;padding:8px;overflow:auto;
max-height:160px;white-space:pre-wrap}input,select{background:#222;color:#eee;border:1px solid #444;
border-radius:6px;padding:8px}.grid{display:grid;grid-template-columns:repeat(3,64px);gap:4px}
.grid button{height:56px;font-size:20px;padding:0}img.cam{width:100%;max-width:720px;background:#000;
border-radius:10px}.cols{display:flex;flex-wrap:wrap;gap:14px}.cols>div{flex:1;min-width:300px}
#chatlog{height:220px;overflow:auto;background:#000;border-radius:8px;padding:8px}
.me{color:#8cf}.robot{color:#9e9}.heard{color:#fb6}"""

HEAD = ("<!doctype html><html><head><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>AuRoRA</title><style>" + CSS + "</style></head><body>"
        "<header><b>AuRoRA</b> <a href=/>Home</a><a href=/face>Face</a>"
        "<a href=/tests>Tests</a>"
        "<a href=/drive>Drive + Chat</a></header><main>")
FOOT = "</main></body></html>"

INDEX = HEAD + """<h1>AuRoRA WebUI</h1>
<div class=card><a href=/face><button>Face</button></a>
Full-screen robot face (same expressions + volume lips as the LCD).</div>
<div class=card><a href=/tests><button>Hardware tests</button></a>
One card per test: run, watch output, pass/fail/skip, download report.</div>
<div class=card><a href=/drive><button>Drive + Chat</button></a>
Camera feed, hold-to-drive pad (WASD/arrows), pan-tilt, find-master,
chatbot + heard speech.</div>
<div class=card><p class=warn>LAN only, no login in v1. Never port-forward
this page. Driving goes through the safety gate; release = stop.</p></div>
""" + FOOT

TESTS = HEAD + """<h1>Hardware tests</h1>
<p id=summary></p><p><a href=/api/tests/report.md download>
<button>Download report .md</button></a>
<button class=stop onclick=cancel()>Cancel running test</button></p>
<div id=cards></div>
<script>
let confirmState={};
async function api(p,m,b){let r=await fetch(p,{method:m||'GET',
headers:{'Content-Type':'application/json'},body:b?JSON.stringify(b):null});
return r.json()}
async function refresh(){let d=await api('/api/tests');
document.getElementById('summary').textContent='pass '+d.summary.pass+
' / fail '+d.summary.fail+' / skip '+d.summary.skip+' / not run '+
d.summary.not_run+(d.running?' — running: '+d.running:'');
let h='';d.steps.forEach((s,i)=>{h+='<div class=card><h3>'+(i+1)+'. '+
s.title+'</h3><p>'+s.what+'</p>'+(s.warn?'<p class=warn>⚠ '+s.warn+'</p>':'')+
'<p>Status: <b>'+s.status+'</b>'+(s.result?' · Result: <b>'+s.result+
'</b>':'')+'</p>'+(s.needs_confirm?'<label><input type=checkbox id=cf_'+
s.id+' '+(confirmState[s.id]?'checked':'')+
' onchange="confirmState[\\''+s.id+'\\']=this.checked"> '+
'Robot raised, tracks off ground, power switch reachable</label><br>':'')+
'<button onclick="run(\\''+s.id+'\\')">Run</button>'+
'<button onclick="res(\\''+s.id+'\\',\\'pass\\')">Pass</button>'+
'<button onclick="res(\\''+s.id+'\\',\\'fail\\')">Fail</button>'+
'<button onclick="res(\\''+s.id+'\\',\\'skip\\')">Skip</button>'+
' <input id=note_'+s.id+' placeholder=note value="'+
(s.note||'').replace(/"/g,'&quot;')+'">'+
(s.output?'<pre>'+s.output.replace(/</g,'&lt;')+'</pre>':'')+'</div>'});
document.getElementById('cards').innerHTML=h}
async function run(id){let r=await api('/api/tests/run','POST',
{id:id,confirm:!!confirmState[id]});if(r.error)alert(r.error);refresh()}
async function res(id,v){let n=document.getElementById('note_'+id).value;
await api('/api/tests/result','POST',{id:id,result:v,note:n});refresh()}
async function cancel(){await api('/api/tests/cancel','POST',{});refresh()}
refresh();setInterval(refresh,1500);
</script>""" + FOOT

DRIVE = HEAD + """<h1>Drive + Chat</h1>
<div class=cols><div>
<img class=cam id=cam src="/camera.mjpg?src=oak">
<p>Camera <select id=src onchange="document.getElementById('cam').src=
'/camera.mjpg?src='+this.value"><option value=oak>OAK-D</option>
<option value=pantilt>Pan-tilt</option></select>
<span id=camstate></span></p>
<div class=card id=status>status…</div>
<div class=card><h3>Autonomous</h3>
<button onclick="post('/api/autonomous',{on:true})">Start autonomous</button>
<button class=stop onclick="post('/api/autonomous',{on:false})">Stop autonomous</button>
<p id=autonomous>Autonomous: <b>off</b></p>
<p id=detections>Sees: —</p></div>
<div class=card><h3>Find master</h3>
<button onclick="post('/api/find_master',{on:true})">Start</button>
<button class=stop onclick="post('/api/find_master',{on:false})">Cancel</button>
<button onclick="post('/api/look_around',{})">Look around</button></div>
</div><div>
<div class=card><h3>Drive (hold)</h3>
<p>Speed <input type=range id=speed min=0.05 max=0.4 step=0.05 value=0.2>
<span id=spd>0.20</span> m/s · WASD / arrows too</p>
<div class=grid>
<button data-d=forward_left>↖</button><button data-d=forward>↑</button>
<button data-d=forward_right>↗</button>
<button data-d=left>←</button><button class=stop id=stopbtn>■</button>
<button data-d=right>→</button>
<button data-d=back_left>↙</button><button data-d=back>↓</button>
<button data-d=back_right>↘</button></div></div>
<div class=card><h3>Pan-tilt</h3>
<button onclick="pt(0,45)">Up</button><button onclick="pt(-60,0)">Left</button>
<button onclick="pt(0,0)">Centre</button><button onclick="pt(60,0)">Right</button>
<button onclick="pt(0,-45)">Down</button></div>
<div class=card><h3>Chat</h3><div id=chatlog></div>
<p><input id=chatin size=32 placeholder="Talk to AuRoRA…"
onkeydown="if(event.key=='Enter')chat()">
<button onclick=chat()>Send</button></p>
<p><input id=sayin size=32 placeholder="Say exactly this…">
<button onclick="post('/api/say',{text:document.getElementById('sayin').value})">
Say</button></p></div>
</div></div>
<script>
async function post(p,b){let r=await fetch(p,{method:'POST',
headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});
return r.json().catch(()=>({}))}
let held=null,timer=null;
function sendDrive(){if(held)post('/api/drive',{direction:held,
speed:parseFloat(document.getElementById('speed').value)})}
function start(d){held=d;sendDrive();clearInterval(timer);
timer=setInterval(sendDrive,200)}
function stop(){held=null;clearInterval(timer);post('/api/stop',{})}
document.querySelectorAll('[data-d]').forEach(b=>{
b.addEventListener('pointerdown',e=>{e.preventDefault();start(b.dataset.d)});
['pointerup','pointerleave','pointercancel'].forEach(ev=>
b.addEventListener(ev,stop))});
document.getElementById('stopbtn').onclick=stop;
const keys={w:'forward',s:'back',a:'left',d:'right',arrowup:'forward',
arrowdown:'back',arrowleft:'left',arrowright:'right'};
let down=new Set();
addEventListener('keydown',e=>{let k=e.key.toLowerCase();
if(keys[k]&&!down.has(k)&&document.activeElement.tagName!='INPUT'){
down.add(k);start(keys[k])}if(k==' ')stop()});
addEventListener('keyup',e=>{let k=e.key.toLowerCase();
if(keys[k]){down.delete(k);if(!down.size)stop()}});
addEventListener('blur',stop);
document.getElementById('speed').oninput=e=>
document.getElementById('spd').textContent=
parseFloat(e.target.value).toFixed(2);
function pt(pan,tilt){post('/api/pantilt',{pan:pan,tilt:tilt})}
async function chat(){let i=document.getElementById('chatin');
if(!i.value.trim())return;await post('/api/chat',{text:i.value});
i.value='';refresh()}
async function refresh(){let s=await (await fetch('/api/status')).json();
document.getElementById('status').innerHTML=
'Nearest obstacle: <b>'+(s.nearest_obstacle_m??'—')+'</b> m<br>'+
'Sensors fresh: <b>'+s.sensors_fresh+'</b><br>Pan/tilt: <b>'+
s.pantilt.pan+'° / '+s.pantilt.tilt+'°</b><br>Find-master: <b>'+
s.find_master_state+'</b><br>Speaking: <b>'+s.speaking+'</b>';
document.getElementById('autonomous').innerHTML=
'Autonomous: <b>'+(s.autonomous?'ON':'off')+'</b>';
document.getElementById('detections').textContent='Sees: '+
((s.detections||[]).map(d=>d.label+' '+(d.distance_m!=null?
d.distance_m.toFixed(1)+'m':'')+' ('+d.confidence+')').join(', ')||'—');
document.getElementById('camstate').textContent=
s.camera.oak||s.camera.pantilt?'live':'no frame yet (placeholder)';
let log=document.getElementById('chatlog');
log.innerHTML=s.chat.map(m=>'<div class='+
(m.who=='robot'?'robot':m.who=='heard'?'heard':'me')+'>'+
(m.who=='robot'?'AuRoRA':m.who=='heard'?'Heard':'You')+': '+
m.text.replace(/</g,'&lt;')+'</div>').join('');
log.scrollTop=log.scrollHeight}
refresh();setInterval(refresh,500);
</script>""" + FOOT

# Standalone (no site header): black full-screen face for a phone /
# tablet propped on the robot. Click/tap toggles browser fullscreen.
FACE = """<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content='width=device-width,initial-scale=1'>
<title>AuRoRA face</title><style>
html,body{margin:0;height:100%;background:#000;overflow:hidden}
#face{width:100vw;height:100vh;object-fit:contain;display:block;cursor:pointer}
#state{position:fixed;left:10px;bottom:8px;color:#456;
font-family:system-ui,sans-serif;font-size:13px}
#back{position:fixed;right:10px;bottom:8px;color:#456;
font-family:system-ui,sans-serif;font-size:13px;text-decoration:none}
</style></head><body>
<img id=face src="/face.jpg" alt="AuRoRA face"
onclick="document.fullscreenElement?document.exitFullscreen():
document.documentElement.requestFullscreen()">
<div id=state></div><a id=back href=/>home</a>
<script>
async function refresh(){try{let s=await (await fetch('/api/status')).json();
document.getElementById('state').textContent=s.face_state||''}catch(e){}}
refresh();setInterval(refresh,1000);
// Poll single frames: some browsers freeze MJPEG <img> on frame 1.
const faceImg=document.getElementById('face');
function nextFrame(){const pre=new Image();
pre.onload=()=>{faceImg.src=pre.src;setTimeout(nextFrame,200)};
pre.onerror=()=>setTimeout(nextFrame,1000);
pre.src='/face.jpg?t='+Date.now()}
nextFrame();
</script></body></html>"""

PAGES = {"index": INDEX, "tests": TESTS, "drive": DRIVE, "face": FACE}
