"""Test-only real native QtWebEngine offscreen shell smoke; not a graphical display claim."""
from __future__ import annotations

import hashlib
import json
import os
import socket
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit

import webview
from bridge import desktop, webui
from bridge.cli import main
from PySide6.QtCore import QTimer

out = Path(os.environ["AOK_DESKTOP_EVIDENCE"])
out.mkdir(parents=True, exist_ok=True)
# The host cannot open AF_UNIX display sockets. Exercise the actual shell and
# webview with Qt's offscreen rendering platform. Production guard is unmodified.
assert os.environ.get("QT_QPA_PLATFORM") == "offscreen"
desktop._has_display = lambda _host: True

real_create = webview.create_window
results = {"mode": "real QtWebEngine offscreen renderer; graphical display not verified"}
finished = threading.Event()
entered = threading.Event()

def observe_create(*args, **kwargs):
    window = real_create(*args, **kwargs)
    results["port"] = urlsplit(args[1]).port

    def smoke():
        if entered.is_set():
            return
        entered.set()
        try:
            def evaluate(source):
                response = []
                ready = threading.Event()
                def handle(value):
                    response.append(value)
                    ready.set()
                # Trusted test instrumentation uses native Qt direct execution;
                # pywebview evaluate_js internally uses eval, correctly denied by
                # AOK's strict CSP. No CSP change or production bridge is added.
                QTimer.singleShot(0, window.native,
                    lambda: window.native.webview.page().runJavaScript(
                        "JSON.stringify(" + source + ")", handle))
                if not ready.wait(8):
                    raise RuntimeError("Qt JavaScript observation timed out")
                if response[0] in (None, ""):
                    return None
                return json.loads(response[0])

            results["native_class"] = type(window.native).__name__
            results["renderer"] = webview.renderer
            assert results["renderer"] == "qtwebengine"
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                info = evaluate("""(() => ({title: document.title, page: document.getElementById('page-title')?.innerText, status: document.getElementById('live')?.innerText, footer: document.getElementById('footer')?.innerText, content: document.getElementById('content')?.innerText, url: location.pathname + location.search, cookie: document.cookie}))()""")
                if info and str(info.get("status", "")).lower().startswith("live") and info.get("page") != "Home":
                    evaluate("""(() => { const b=document.querySelector('#nav [data-key="overview"] button'); if(b)b.click(); return !!b; })()""")
                if info and str(info.get("status", "")).lower().startswith("live") and "Review operator workspace readiness" in str(info.get("content")):
                    break
                time.sleep(.25)
            else:
                results["observed_info"] = info
                raise RuntimeError("dashboard never reported live authenticated fixture data")
            assert info["url"] == "/" and "bridge_session" not in info["cookie"]
            results["overview"] = {key: info[key] for key in ("title", "page", "status", "footer", "url")}
            evaluate("""(() => {window.__desktopSmoke = null; fetch('/api/overview').then(async r => {let d=await r.json();let p=d.projects[0];let response=await fetch('/api/projects/'+p.pid+'/tasks/T0001/actions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'approve'})});window.__desktopSmoke={status:r.status,actions:d.actions,taskCount:d.tasks.length,project:p.name,approvalStatus:response.status};});return true})()""")
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                data = evaluate("window.__desktopSmoke")
                if data is not None:
                    break
                time.sleep(.2)
            else:
                raise RuntimeError("native renderer failed to fetch authenticated API")
            results["api"] = data
            assert data["status"] == 200 and data["actions"] is False and data["taskCount"] >= 1 and data["approvalStatus"] == 405
            # Native QWidget screenshot is offscreen rendered (not a browser
            # screenshot, and not evidence of a physical OS display).
            def capture(name):
                captured = threading.Event()
                screenshot = {}
                def snapshot():
                    try:
                        pixmap = window.native.grab()
                        path = out / f"desktop-offscreen-{name}.png"
                        screenshot.update(saved=bool(pixmap.save(str(path))),
                                          width=pixmap.width(), height=pixmap.height())
                    finally:
                        captured.set()
                QTimer.singleShot(0, window.native, snapshot)
                if not captured.wait(10):
                    raise RuntimeError("Qt native screenshot did not complete")
                assert screenshot["saved"]
                return screenshot

            results["screenshots"] = {"overview": capture("overview")}
            assert evaluate("""(() => {const b=Array.from(document.querySelectorAll('button')).find(x=>['Inspect next','Open next task'].includes(x.innerText.trim()));if(!b)return false;b.click();return true})()""")
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                detail = evaluate("""(() => {const d=document.getElementById('drawer');return {visible:!!d&&!d.hidden,text:d?.innerText||''}})()""")
                if detail and detail["visible"] and "Review operator workspace readiness" in detail["text"]:
                    break
                time.sleep(.25)
            else:
                raise RuntimeError("native UI Open next task did not expose the actual task drawer")
            results["task_detail"] = {"visible":True,"fixture_objective_present":True}
            # A native offscreen compositor can lag the DOM update. Retain a
            # second screenshot only if its actual pixels/PNG bytes changed;
            # inspect it visually before archiving as task-detail evidence.
            overview_sha = hashlib.sha256((out / "desktop-offscreen-overview.png").read_bytes()).hexdigest()
            deadline = time.monotonic() + 5
            detail_path = out / "desktop-offscreen-task-detail.png"
            while time.monotonic() < deadline:
                time.sleep(.4)
                candidate = capture("task-detail")
                if hashlib.sha256(detail_path.read_bytes()).hexdigest() != overview_sha:
                    results["screenshots"]["task-detail"] = candidate
                    break
            else:
                detail_path.unlink(missing_ok=True)
                results["screenshots"]["task-detail"] = {"saved":False, "reason":"offscreen compositor did not produce a distinct frame; DOM verified separately"}
            results["status"] = "PASS"
        except Exception as error:
            results["status"] = "FAIL"
            results["error_type"] = type(error).__name__
            results["error"] = str(error).split("?code=",1)[0]
        finally:
            window.destroy()
            finished.set()

    window.events.loaded += smoke
    return window

webview.create_window = observe_create
main(["desktop","--read-only"])
if not finished.wait(5):
    raise RuntimeError("desktop verification did not complete")
assert results["status"] == "PASS", results
results["gui_loop_returned"] = True
try:
    conn = socket.create_connection(("127.0.0.1", results["port"]), timeout=1)
except OSError:
    results["listener_closed"] = True
else:
    conn.close()
    raise RuntimeError("desktop server remained reachable after native window close")
server = webui.make_server(results["port"])
server.server_close()
results["port_reusable"] = True
(out / "desktop-offscreen-result.json").write_text(json.dumps(results,indent=2)+"\n")
print(json.dumps(results,indent=2),flush=True)
