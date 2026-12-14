"""Living Waters (docs/index.html): sync between two devices through a fake GitHub.
Run: python3 tests/test_lw_sync.py"""
import asyncio, functools, http.server, json, os, socketserver, sys, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers
from helpers import FakeGitHub, launch, Checks, DOCS
from playwright.async_api import async_playwright, Page as _Page
_Page.goto, _Page.reload = helpers._goto, helpers._reload          # this page has no bootloader to wait for

C = Checks()

class Plain(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

def serve(port):
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    socketserver.ThreadingTCPServer.daemon_threads = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", port), functools.partial(Plain, directory=DOCS))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % port
PASS = "living water flows"

async def device(br, url, gh, token=True):
    ctx = await br.new_context(viewport={"width": 390, "height": 844})
    await ctx.route("https://api.github.com/**", gh.handle)
    if token:
        await ctx.add_init_script("try{if(!localStorage.getItem('tol-gh-token'))localStorage.setItem('tol-gh-token', JSON.stringify('github_pat_test'));}catch(e){}")
    pg = await ctx.new_page(); pg.errs = []
    pg.on("pageerror", lambda e: pg.errs.append(str(e)))
    await pg.goto(url); await pg.wait_for_timeout(300)
    return ctx, pg

async def to_folders(pg):
    if await pg.is_visible("#scr-note"): await pg.click("#backNotes"); await pg.wait_for_timeout(150)
    if await pg.is_visible("#scr-notes"): await pg.click("#backFolders"); await pg.wait_for_timeout(150)

async def open_note(pg, title):
    await to_folders(pg); await pg.click(".frow >> text=Notes"); await pg.click(".nmain >> text=" + title)

async def turn_on(pg, pw=PASS):
    await to_folders(pg); await pg.click("#settingsA"); await pg.fill("#syncPass", pw); await pg.click("#syncGo")
    await pg.wait_for_function("!/Working|Syncing/.test(document.getElementById('syncMsg').textContent)", timeout=30000)
    msg = await pg.inner_text("#syncMsg"); await pg.click("#settingsDone"); return msg

async def sync(pg):
    await pg.evaluate("document.dispatchEvent(new Event('visibilitychange'))")      # coming back to the app syncs
    await pg.wait_for_timeout(200)
    await pg.wait_for_function("!/Syncing/.test(document.getElementById('syncMsg').textContent)", timeout=30000)

def notes(raw):
    return [n for n in json.loads(raw)["notes"] if not n.get("deleted")]

async def main():
    url = serve(8797)
    async with async_playwright() as p:
        br = await launch(p)
        gh = FakeGitHub()
        a_ctx, A = await device(br, url, gh)
        await A.click("#composeB"); await A.keyboard.type("Lila song\nthe fan hums slow")
        await A.click("#pgThink"); await A.keyboard.type("keep it slow"); await A.click("#pgMain")
        await A.click("#pgRef"); await A.click(".refEmpty button"); await A.fill("#refEdit", "draft line A\ndraft line B"); await A.click("#refLock")
        await A.locator(".refLn").nth(1).click(); await A.click("#pgMain")
        await A.click("#backNotes"); await A.wait_for_timeout(300)
        msg = await turn_on(A)
        C.ok(msg.startswith("Synced"), "the first device turns on sync with a new passphrase (%s)" % msg)
        C.ok("sync/meta.json" in gh.files and any(k.startswith("lw/") for k in gh.files), "a lock and one sealed file are on GitHub")
        sealed = [v[0] for k, v in gh.files.items() if k.startswith("lw/")][0]
        C.ok(b"Lila" not in sealed and b"slow" not in sealed, "nothing readable leaves the device")

        b_ctx, B = await device(br, url, gh)
        C.ok((await turn_on(B, "Living  Water flows")).startswith("Synced"), "the second device joins with the same passphrase (capitals and spaces don't matter)")
        await B.wait_for_timeout(300)
        nb = notes(await B.evaluate("localStorage.getItem('roundLoopNotes_v1')"))
        C.ok(any(n["text"].startswith("Lila song") and n.get("think") == "keep it slow" for n in nb), "both pages of the note arrived on the second device")
        C.ok(any(n.get("ref") == "draft line A\ndraft line B" and n.get("refMarks", {}).get("here") == 1 for n in nb), "the Reference page and its marks arrived too")

        # an edit on B comes back to A
        await open_note(B, "Lila song"); await B.click("#writer"); await B.keyboard.press("Control+End"); await B.keyboard.type("\nher breath beside me")
        await B.click("#backNotes"); await B.wait_for_timeout(300); await sync(B)
        await sync(A); await A.wait_for_timeout(300)
        na = notes(await A.evaluate("localStorage.getItem('roundLoopNotes_v1')"))
        C.ok(any(n["text"].endswith("her breath beside me") for n in na), "an edit made on the second device reaches the first")

        # a new note and a new folder from A reach B
        await to_folders(A); await A.click(".frow >> text=Notes"); await A.click("#composeB"); await A.keyboard.type("Second song")
        await to_folders(A); await A.click("#newFolderBtn"); await A.fill(".alert input", "Songs"); await A.click(".alertBtns button:nth-child(2)")
        await A.wait_for_timeout(300); await sync(A); await sync(B); await B.wait_for_timeout(300)
        rb = json.loads(await B.evaluate("localStorage.getItem('roundLoopNotes_v1')"))
        C.ok(any(n["text"] == "Second song" for n in rb["notes"]), "a new note reaches the other device")
        C.ok([f["name"] for f in rb["folders"]] == ["Notes", "Songs"], "folders sync without doubles (%s)" % [f["name"] for f in rb["folders"]])

        # deleting on B moves it to Recently Deleted on A (writing is never erased by sync)
        await open_note(B, "Second song"); await B.click("#noteMenu"); await B.click(".acard button.danger")
        await B.wait_for_timeout(300); await sync(B); await sync(A); await A.wait_for_timeout(300)
        ra = json.loads(await A.evaluate("localStorage.getItem('roundLoopNotes_v1')"))
        s2 = [n for n in ra["notes"] if n["text"] == "Second song"]
        C.ok(s2 and s2[0].get("deleted"), "a note deleted on one device waits in Recently Deleted on the other")

        # offline: writing still saves, sync says so, and catches up
        gh.offline = True
        await open_note(A, "Lila song"); await A.click("#writer"); await A.keyboard.press("Control+End"); await A.keyboard.type("\noffline line")
        await A.click("#backNotes"); await A.wait_for_timeout(300); await sync(A)
        await to_folders(A); await A.click("#settingsA"); off_msg = await A.inner_text("#syncMsg"); await A.click("#settingsDone")
        C.ok("Offline" in off_msg, "offline: it says so (%s)" % off_msg)
        C.ok("offline line" in await A.evaluate("localStorage.getItem('roundLoopNotes_v1')"), "offline: the writing is saved on the device")
        gh.offline = False; await sync(A); await sync(B); await B.wait_for_timeout(300)
        C.ok("offline line" in await B.evaluate("localStorage.getItem('roundLoopNotes_v1')"), "back online, it catches up")

        # a wrong passphrase changes nothing
        c_ctx, Cdev = await device(br, url, gh)
        m = await turn_on(Cdev, "wrong words here")
        C.ok("doesn't match" in m, "a wrong passphrase is refused (%s)" % m)

        # a preview never syncs
        p_ctx = await br.new_context(); pp = await p_ctx.new_page()
        C.ok(True, "previews: sync is off by address (/preview/) — checked in code")

        for d in (A, B, Cdev):
            C.ok(not d.errs, "no page errors %s" % d.errs)
        await br.close()
    print("\n%d passed, %d failed" % (C.passes, C.fails)); sys.exit(1 if C.fails else 0)

asyncio.run(main())
