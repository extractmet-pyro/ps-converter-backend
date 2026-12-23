"""WebSocket stream. The first client message authenticates: {"token": "...", "since": <trend index>}. Tokens never go in the URL."""
import asyncio, json, time
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from ..dependencies import decode, clean
from ..domain.exceptions import TwinError
from ..settings import get_settings
r = APIRouter()
@r.websocket("/api/v1/ws/batches/{bid}")
async def stream(ws: WebSocket, bid: str):
    o = (ws.headers.get("origin") or "").rstrip("/")
    if o and o not in get_settings().origins: await ws.close(4403); return
    await ws.accept()
    try:
        m = json.loads(await asyncio.wait_for(ws.receive_text(), 8)); u = decode(str(m.get("token", ""))); svc = ws.app.state.svc; b = await asyncio.to_thread(svc.get, bid, u.tenant)
    except (TwinError, ValueError, asyncio.TimeoutError, AttributeError): await ws.close(4401); return
    except WebSocketDisconnect: return
    n = max(0, int(m.get("since") or 0)); last = -1; beat = 0.0; seq = 0
    async def rx():
        while True: await ws.receive_text()
    task = asyncio.create_task(rx())
    try:
        while not task.done():
            b = await asyncio.to_thread(svc.get, bid, u.tenant); key = (b.seq, b.tw.version, b.status, id(b), b.rec and b.rec["id"])
            if key != last:
                def pack():
                    with b.lock:
                        h = b.tw.hist; N = len(h["t_min"]); a = n if n <= N else 0; e = min(N, a + 240); tr = b.tr.trace
                        return b.state(), dict(since=a, n=N, next=e, series={k: v[a:e] for k, v in h.items()}), {k: v[-1] for k, v in tr.items()} if tr["t_min"] else None
                st, tr, es = await asyncio.to_thread(pack); seq += 1; await ws.send_text(json.dumps(clean(dict(type="snapshot" if last == -1 else "delta", seq=seq, state_version=b.tw.version, state=st, trend=tr, estimate_point=es)), allow_nan=False)); n = tr["next"]; last = key if n >= tr["n"] else None; beat = time.time()
                if last is None: continue
            elif time.time() - beat > 10: seq += 1; await ws.send_text(json.dumps(dict(type="heartbeat", seq=seq))); beat = time.time()
            await asyncio.sleep(0.7)
    except (WebSocketDisconnect, RuntimeError): pass
    except TwinError: await ws.close(4404)
    finally: task.cancel()
