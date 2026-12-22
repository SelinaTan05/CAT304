"""Browser acceptance against an isolated PostgreSQL UI fixture.

All records and audio are synthetic UI samples. Never run against a live database.
"""
import argparse
import io
import json
import math
import socket
import threading
import time
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import uvicorn
from playwright.sync_api import sync_playwright

from classguard.engine import to_wav
from classguard.secure import Store, create_app
from classguard.server import Feed
from tests.test_secure import temporary_postgres


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--screenshots",type=Path)
    p.add_argument("--chromium")
    p.add_argument("--seconds",type=int,default=0)
    p.add_argument("--result",type=Path)
    args=p.parse_args()
    with TemporaryDirectory() as temp, temporary_postgres() as dsn:
        key=Path(temp)/"key"; key.write_bytes(__import__("os").urandom(32)); key.chmod(0o600)
        store=Store(dsn,key)
        for role in ("teacher","admin"):
            store.create_user(role,"Synthetic-test-password-42",role)
        now=time.time()
        tone=b"".join(int(2000*math.sin(2*math.pi*440*i/16000)).to_bytes(2,"little",signed=True) for i in range(32000))
        wav=to_wav(tone)
        categories=("Possible threat","Possible distress","Possible hazard","Call for help")
        def seed(i):
            return store.add(uuid4().hex,dict(level="high" if i%3==0 else "review",
                category=categories[i%4],summary="Synthetic UI sample for staff review.",
                reason="Generated fixture for dashboard validation.",source="Synthetic UI fixture",
                transcript="Synthetic example text for interface testing.",quote="",
                sounds={"Shout":0.43}),now-i*1800,"room1",wav)
        records=[seed(i) for i in range(125)]
        store.review(records[1]["id"],"real","teacher")
        store.review(records[2]["id"],"unsure","teacher")
        status=dict(mode="Demo Mode — Replay Complete",database="connected",broker=True,verifier="local",
            listening=False,edge=dict(profile="balanced",semantic=True,capture_ok=True,gaps=0,dropped=0,
            speech_skipped=0,speech_errors=0,mode="complete"),queue_depth=0,failed=0,missed=0,
            started_at=now,last_heartbeat_at=now)
        with socket.socket() as s:
            s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
        url=f"http://127.0.0.1:{port}"
        feed=Feed(); server=uvicorn.Server(uvicorn.Config(create_app(store,feed,status,url),host="127.0.0.1",port=port,log_level="error"))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        while not server.started: time.sleep(.05)
        checks=[]
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=args.chromium,args=["--no-sandbox"])
                page=browser.new_page(viewport={"width":1440,"height":900})
                def shot(name):
                    if args.screenshots:
                        args.screenshots.mkdir(parents=True,exist_ok=True)
                        page.screenshot(path=str(args.screenshots/(name+".png")),full_page=True)
                def login(role):
                    page.get_by_label("Username").fill(role)
                    page.get_by_label("Password").fill("Synthetic-test-password-42")
                    page.get_by_role("button",name="Sign in").click()
                    page.get_by_role("heading",name="Overview").wait_for()
                page.goto(url);shot("01-sign-in");login("admin")
                page.get_by_role("button",name="Total incidents").wait_for()
                assert "125" in page.get_by_role("button",name="Total incidents").inner_text()
                shot("02-overview");checks.append("aggregate beyond 100")
                def nav(name):
                    page.get_by_role("navigation",name="Main navigation").get_by_role("button",name=name,exact=True).click()
                    page.get_by_role("heading",name=name,exact=True).first.wait_for()
                nav("Incidents")
                page.get_by_text("125 records").wait_for()
                page.get_by_role("button",name="Next",exact=True).click()
                page.get_by_text("26–50").wait_for()
                page.get_by_label("Severity").select_option("high")
                page.get_by_text("42 records").wait_for()
                page.locator(".recent-list button").first.click()
                page.get_by_role("heading",name="Assessment").wait_for()
                shot("03-incidents");checks.append("pagination and severity")
                page.get_by_role("button",name="Needs further review",exact=True).click()
                page.get_by_text("Saved.",exact=True).wait_for()
                page.get_by_text("Last reviewed by admin",exact=False).wait_for()
                checks.append("review attribution")
                nav("Analytics");page.get_by_text("Category distribution").wait_for();shot("04-analytics")
                nav("System Health");page.get_by_text("Demo Mode — Replay Complete").first.wait_for();shot("05-health")
                nav("Audit Log");page.get_by_text("Recorded actions").wait_for();shot("06-audit")
                nav("Settings");page.get_by_text("Evidence retention").wait_for();shot("07-settings")
                for w,h in [(1366,768),(768,1024),(360,740),(390,844)]:
                    page.set_viewport_size({"width":w,"height":h})
                    if w<=800:
                        page.get_by_role("button",name="Open navigation").click()
                    nav("Overview")
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                    shot(f"08-overview-{w}")
                checks.append("five viewport widths")
                page.get_by_role("button",name="Open navigation").click()
                nav("Incidents")
                page.locator(".recent-list button").first.click()
                page.get_by_role("heading",name="Assessment").wait_for()
                shot("09-mobile-incident")
                audio=page.locator("audio")
                audio.evaluate("(a) => a.play()")
                page.wait_for_function("document.querySelector('audio').currentTime > 0")
                audio.evaluate("(a) => a.pause()")
                checks.append("mobile detail and audio playback")
                page.set_viewport_size({"width":1440,"height":900})
                page.get_by_role("button",name="Sign out").click()
                login("teacher")
                assert page.get_by_role("button",name="Settings",exact=True).count()==0
                assert page.request.get(url+"/api/audit").status==403
                checks.append("teacher RBAC")
                seed(126);seed(127);feed.publish({"type":"refresh"})
                page.get_by_role("button",name="Open note",exact=True).wait_for(timeout=15000)
                page.get_by_role("button",name="Notifications",exact=True).click()
                assert page.locator(".notification-panel button").count()>=4
                checks.append("multiple notifications")
                page.route("**/api/monitor*",lambda route: route.abort())
                page.evaluate("window.dispatchEvent(new Event('focus'))")
                page.get_by_text("Dashboard data is stale. Reconnecting…").wait_for()
                page.unroute("**/api/monitor*")
                page.evaluate("window.dispatchEvent(new Event('focus'))")
                page.get_by_text("Dashboard data is stale. Reconnecting…").wait_for(state="hidden")
                checks.append("network failure and recovery")
                store.db.execute("UPDATE cg_sessions SET expires_at=now()-interval '1 second'")
                page.evaluate("window.dispatchEvent(new Event('focus'))")
                page.get_by_role("heading",name="Staff sign in").wait_for()
                checks.append("session expiry")
                browser.close()
            end=time.monotonic()+args.seconds
            start=time.monotonic(); cycles=0; failures=0; latencies=[]
            while time.monotonic()<end:
                t=time.monotonic()
                try:
                    store.search(limit=25); store.analytics(0,1e12); cycles+=1
                except Exception: failures+=1
                latencies.append((time.monotonic()-t)*1000)
                time.sleep(min(5,max(0,end-time.monotonic())))
            if args.result:
                import resource
                args.result.write_text(json.dumps(dict(scope="isolated synthetic database and browser fixture",
                    checks=checks,requested_seconds=args.seconds,elapsed_seconds=time.monotonic()-start,
                    cycles=cycles,failures=failures,max_query_ms=max(latencies,default=0),
                    peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),indent=2)+"\n")
            print("PASS",checks,flush=True)
        finally:
            server.should_exit=True;thread.join(10);store.close()


if __name__=="__main__":
    main()
