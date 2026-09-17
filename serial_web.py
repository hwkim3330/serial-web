#!/usr/bin/env python3
"""시리얼 포트를 브라우저에서 쓰는 웹 터미널.

    python3 tools/serial_web.py [--port /dev/ttyUSB1] [--baud 9600]
    -> http://localhost:8765

왜 로컬 서버인가: 브라우저에서 시리얼을 직접 잡는 WebSerial 은 크롬 전용에
사용자 제스처가 필요하고, 페이지를 Artifact 로 올리면 CSP 가 로컬 접근을
막는다. stdlib + pyserial 만으로 도는 작은 서버가 제일 확실하다.

RX 는 SSE(Server-Sent Events)로 흘려보낸다. WebSocket 을 쓰면 의존성이
늘고, 이 용도에는 단방향 스트림 + 별도 POST 로 충분하다.
"""
import argparse, json, queue, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import serial

ser = None
ser_lock = threading.Lock()
subscribers = []
sub_lock = threading.Lock()
state = {"port": "", "baud": 0, "connected": False, "rx": 0, "tx": 0}


def open_port(port, baud):
    global ser
    with ser_lock:
        if ser:
            try: ser.close()
            except Exception: pass
        ser = serial.Serial(port, baud, timeout=0.05)
        state.update(port=port, baud=baud, connected=True)


def reader():
    while True:
        try:
            with ser_lock:
                s = ser
            if s is None:
                time.sleep(0.1); continue
            data = s.read(4096)
            if data:
                state["rx"] += len(data)
                push({"t": "rx", "d": data.decode("latin-1")})
        except Exception as e:
            state["connected"] = False
            push({"t": "err", "d": str(e)})
            time.sleep(1)


def push(msg):
    line = "data: " + json.dumps(msg) + "\n\n"
    with sub_lock:
        dead = []
        for q in subscribers:
            try: q.put_nowait(line)
            except Exception: dead.append(q)
        for q in dead: subscribers.remove(q)


PAGE = r"""<!doctype html><html lang=ko><meta charset=utf-8>
<title>Serial Terminal</title>
<style>
:root{--bg:#0f1115;--fg:#d6dae3;--dim:#7b8393;--acc:#5aa9e6;--line:#232833;--warn:#e6a15a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;height:100vh;display:flex;flex-direction:column}
header{padding:10px 14px;border-bottom:1px solid var(--line);display:flex;gap:14px;align-items:center;flex-wrap:wrap}
h1{font-size:14px;margin:0;font-weight:600;letter-spacing:.02em}
.sp{flex:1}
select,input,button{background:#171b22;color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:5px 9px;font:inherit}
button{cursor:pointer}button:hover{border-color:var(--acc)}
.dot{width:8px;height:8px;border-radius:50%;background:#555;display:inline-block;margin-right:6px}
.dot.on{background:#5ac77b}.dot.off{background:#c75a5a}
#out{flex:1;overflow:auto;padding:12px 14px;white-space:pre-wrap;word-break:break-all}
#out .ts{color:var(--dim)}
footer{border-top:1px solid var(--line);padding:9px 14px;display:flex;gap:9px;align-items:center}
#tx{flex:1}
small{color:var(--dim)}
label{color:var(--dim);font-size:12px}
</style>
<header>
  <h1><span id=dot class=dot></span><span id=title>Serial</span></h1>
  <label>Baud <select id=baud></select></label>
  <label><input type=checkbox id=hex> HEX</label>
  <label><input type=checkbox id=ts checked> 시각</label>
  <span class=sp></span>
  <small id=stat></small>
  <button id=clr>지우기</button>
</header>
<div id=out></div>
<footer>
  <input id=tx placeholder="보낼 내용 — Enter 로 전송">
  <label>줄끝 <select id=eol><option value="">없음</option><option value="\n">LF</option><option value="\r\n" selected>CRLF</option><option value="\r">CR</option></select></label>
  <button id=send>전송</button>
</footer>
<script>
const out=document.getElementById('out'),dot=document.getElementById('dot'),stat=document.getElementById('stat');
const hex=document.getElementById('hex'),tsc=document.getElementById('ts');
let buf='';
for(const b of [300,1200,2400,4800,9600,19200,38400,57600,115200,230400,460800,921600]){
  const o=document.createElement('option');o.value=b;o.textContent=b;baud.appendChild(o);
}
function stamp(){const d=new Date();return d.toTimeString().slice(0,8)+'.'+String(d.getMilliseconds()).padStart(3,'0');}
function append(s){
  const atEnd = out.scrollHeight-out.scrollTop-out.clientHeight < 40;
  if(hex.checked){
    s=[...s].map(c=>c.charCodeAt(0).toString(16).padStart(2,'0')).join(' ')+' ';
  }
  if(tsc.checked){
    buf+=s;
    const parts=buf.split(/\r?\n/); buf=parts.pop();
    for(const p of parts){
      const e=document.createElement('div');
      const t=document.createElement('span');t.className='ts';t.textContent=stamp()+'  ';
      e.appendChild(t);e.appendChild(document.createTextNode(p));out.appendChild(e);
    }
  } else { out.appendChild(document.createTextNode(s)); }
  while(out.childNodes.length>4000) out.removeChild(out.firstChild);
  if(atEnd) out.scrollTop=out.scrollHeight;
}
const es=new EventSource('/stream');
es.onmessage=e=>{const m=JSON.parse(e.data); if(m.t==='rx')append(m.d); else if(m.t==='err')append('\n[!] '+m.d+'\n');};
es.onerror=()=>{dot.className='dot off';};
async function poll(){
  try{const r=await fetch('/state');const s=await r.json();
    dot.className='dot '+(s.connected?'on':'off');
    document.getElementById('title').textContent=s.port;
    baud.value=s.baud; stat.textContent='RX '+s.rx+'  TX '+s.tx;
  }catch(e){dot.className='dot off';}
}
poll();setInterval(poll,1000);
baud.onchange=()=>fetch('/baud?rate='+baud.value);
document.getElementById('clr').onclick=()=>{out.textContent='';buf='';};
async function send(){
  const eolv=JSON.parse('"'+document.getElementById('eol').value+'"');
  await fetch('/tx',{method:'POST',body:tx.value+eolv});
  tx.value='';
}
document.getElementById('send').onclick=send;
tx.addEventListener('keydown',e=>{if(e.key==='Enter')send();});
</script>
</html>"""


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def _send(self, code, body, ctype="text/plain; charset=utf-8", extra=None):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif u.path == "/state":
            self._send(200, json.dumps(state), "application/json")
        elif u.path == "/baud":
            rate = int(parse_qs(u.query).get("rate", ["9600"])[0])
            try:
                open_port(state["port"], rate); self._send(200, "ok")
            except Exception as e:
                self._send(500, str(e))
        elif u.path == "/stream":
            q = queue.Queue(maxsize=500)
            with sub_lock: subscribers.append(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                while True:
                    try: line = q.get(timeout=15)
                    except queue.Empty: line = ": ping\n\n"
                    self.wfile.write(line.encode()); self.wfile.flush()
            except Exception:
                pass
            finally:
                with sub_lock:
                    if q in subscribers: subscribers.remove(q)
        else:
            self._send(404, "no")

    def do_POST(self):
        if urlparse(self.path).path == "/tx":
            n = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(n)
            try:
                with ser_lock: ser.write(data)
                state["tx"] += len(data)
                self._send(200, "ok")
            except Exception as e:
                self._send(500, str(e))
        else:
            self._send(404, "no")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="/dev/ttyUSB1")
    ap.add_argument("--baud", type=int, default=9600)
    ap.add_argument("--listen", type=int, default=8765)
    a = ap.parse_args()
    open_port(a.port, a.baud)
    threading.Thread(target=reader, daemon=True).start()
    print(f"  {a.port} @ {a.baud}  ->  http://localhost:{a.listen}")
    ThreadingHTTPServer(("127.0.0.1", a.listen), H).serve_forever()
