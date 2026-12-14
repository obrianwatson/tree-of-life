"""BOLW, the writing app at the site's front door (docs/index.html): Apple Notes' three screens with the
writer's own additions (the timers and Hold, Blind, tabs, [[links]], Bar Mode). One plain file, no libraries.
Also checks that the old book still opens at its own address (book.html) and that its writing is untouched."""
import asyncio, functools, http.server, os, socketserver, sys, threading
from playwright.async_api import async_playwright
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers
from helpers import launch, DOCS
from playwright.async_api import Page
Page.goto, Page.reload = helpers._goto, helpers._reload     # this app has no bootloader to wait for

FAILS = []
def check(name, ok, got=""):
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else "   -> " + str(got)[:200]))
    if not ok: FAILS.append(name)

class Plain(http.server.SimpleHTTPRequestHandler):     # the site exactly as published ("/" is index.html)
    def log_message(self, *a): pass

def serve(port):
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    socketserver.ThreadingTCPServer.daemon_threads = True
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", port), functools.partial(Plain, directory=DOCS))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % port

async def run(br, url, phone):
    kw = dict(viewport={"width": 390, "height": 800}, has_touch=True) if phone else dict(viewport={"width": 1280, "height": 800})
    ctx = await br.new_context(**kw); pg = await ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    tag = "phone" if phone else "laptop"
    val = lambda: pg.input_value("#writer")
    await pg.goto(url); await pg.wait_for_timeout(400)
    check(tag + ": opens on the notes list with the baobab", await pg.is_visible("#scr-notes") and await pg.evaluate("document.querySelector('.logo').getAttribute('src')") == "logo.svg")

    # a note, a folder, search, swipe to delete, Recently Deleted
    await pg.click("#composeB"); await pg.keyboard.type("Golden leaves fall\nAs I blow my trees"); await pg.wait_for_timeout(500)
    await pg.click("#backNotes"); await pg.wait_for_timeout(150)
    check(tag + ": the note is listed by its first line", "Golden leaves fall" in await pg.inner_text("#notesBody"))
    await pg.click("#composeB"); await pg.click("#backNotes"); await pg.wait_for_timeout(150)
    check(tag + ": an empty new note disappears", await pg.inner_text("#noteCount") == "1 Note", await pg.inner_text("#noteCount"))
    await pg.click("#backFolders"); await pg.click("#newFolderBtn"); await pg.fill(".alert input", "Songs"); await pg.click(".alertBtns button[type=submit]"); await pg.wait_for_timeout(150)
    check(tag + ": a new folder", "Songs" in await pg.inner_text("#foldersBody"))
    await pg.fill("#qAll", "blow my"); await pg.wait_for_timeout(150)
    check(tag + ": search finds the note", "Golden leaves fall" in await pg.inner_text("#foldersBody")); await pg.fill("#qAll", "")
    await pg.locator("#foldersBody .frow").first.click(); await pg.wait_for_timeout(150)
    row = pg.locator("#notesBody .nrow").first; await row.locator(".dl").evaluate("b => b.click()"); await pg.wait_for_timeout(150)
    await pg.click("#backFolders"); await pg.wait_for_timeout(150)
    check(tag + ": a deleted note waits in Recently Deleted", "Recently Deleted" in await pg.inner_text("#foldersBody"))
    await pg.click("text=Recently Deleted"); await pg.locator("#notesBody .nmain").first.click(); await pg.click('.acard button:has-text("Recover")'); await pg.wait_for_timeout(150)
    await pg.click("#backFolders"); await pg.locator("#foldersBody .frow").first.click(); await pg.wait_for_timeout(150)
    check(tag + ": and comes back", "Golden leaves fall" in await pg.inner_text("#notesBody"))

    # tabs and links
    await pg.locator("#notesBody .nmain").first.click(); await pg.click("#writer"); await pg.keyboard.press("Control+End"); await pg.keyboard.type("\n[[Second song]]"); await pg.wait_for_timeout(500)
    check(tag + ": one note open, no tab strip", await pg.is_hidden("#tabBar"))
    await pg.click(".linkChip"); await pg.wait_for_timeout(200)
    check(tag + ": a link opens the other note in a tab", await pg.locator(".tab").count() == 2 and (await val()).startswith("Second song"))
    await pg.locator(".tab .tl").first.click(); await pg.wait_for_timeout(150)

    # the timers, Blind, Hold
    await pg.click("#startBtn"); await pg.click("#writer"); await pg.keyboard.press("Control+End"); await pg.keyboard.type(" more words flowing now", delay=30); await pg.wait_for_timeout(1200)
    check(tag + ": typing counts as active time", await pg.inner_text("#activeT") != "00:00:00")
    await pg.click("#blindBtn"); check(tag + ": Blind hides the words", await pg.evaluate("writer.classList.contains('blind')")); await pg.click("#blindBtn")
    check(tag + ": there is no No Backspace", await pg.locator("#noDelBtn").count() == 0)

    # Bar Mode
    await pg.click("#barBtn"); await pg.fill(".bm input", "3"); await pg.click(".bmGo"); await pg.wait_for_timeout(200)
    sealed = await val()
    check(tag + ": Bar Mode seals what was already written", sealed.endswith("\n") and await pg.is_visible("#lockBtn") and await pg.is_hidden("#blindBtn"))
    await pg.evaluate("writer.focus(); writer.setSelectionRange(2, 2)"); await pg.keyboard.press("Delete"); await pg.keyboard.press("Backspace")
    check(tag + ": sealed words can't be changed", await val() == sealed, await val())
    await pg.keyboard.press("Control+End"); await pg.keyboard.type("Know I got monex"); await pg.keyboard.press("Backspace"); await pg.keyboard.type("y")
    check(tag + ": the live chunk edits freely", (await val()).endswith("Know I got money"))
    await pg.click("#lockBtn"); await pg.wait_for_timeout(150); a = await val(); await pg.keyboard.press("Backspace")
    check(tag + ": the lock seals a chunk early", a.endswith("money\n") and await val() == a)
    await pg.wait_for_timeout(3400)
    check(tag + ": an empty chunk just starts over", await val() == a)
    await pg.keyboard.type("Aha"); await pg.wait_for_timeout(3400); b = await val(); await pg.keyboard.press("Backspace")
    check(tag + ": time running out seals the chunk", b.endswith("Aha\n") and await val() == b, b[-12:])
    check(tag + ": bars are counted and lined", "Bars 2" in await pg.inner_text(".times .w") and await pg.locator(".bl").count() == 2, await pg.inner_text(".times .w"))
    await pg.reload(); await pg.wait_for_timeout(400)
    check(tag + ": after closing and reopening, Bar Mode is still on, paused", await pg.is_visible("#lockBtn") and "Paused" in await pg.inner_text("#activeT"))
    await pg.evaluate("writer.focus(); writer.setSelectionRange(0, 0)"); await pg.keyboard.type("X"); await pg.keyboard.press("Backspace")
    check(tag + ": paused, anything can be edited and the bar lines stay", await val() == b and await pg.locator(".bl").count() == 2, await val())
    await pg.click("#startBtn"); await pg.wait_for_timeout(150)
    await pg.evaluate("writer.focus(); writer.setSelectionRange(0, 0)"); await pg.keyboard.press("Delete")
    check(tag + ": play seals it again", await val() == b)
    await pg.keyboard.type("got money"); await pg.evaluate("writer.setSelectionRange(writer.value.length - 6, writer.value.length - 6)"); await pg.click("#lineBtn"); await pg.wait_for_timeout(150)
    check(tag + ": a bar line at the cursor", (await val()).endswith("got\n money") and await pg.locator(".bl").count() == 3, (await val())[-14:])
    check(tag + ": a bar line puts the countdown back to full", await pg.inner_text("#activeT") == "0:03", await pg.inner_text("#activeT"))
    n0 = await pg.locator(".bl").count(); await pg.keyboard.press("Control+End"); await pg.keyboard.type("next;;"); await pg.wait_for_timeout(150)
    check(tag + ": typing ;; adds a bar line", (await val()).endswith("next\n") and await pg.locator(".bl").count() == n0 + 1, (await val())[-8:])
    await pg.keyboard.type("again"); await pg.keyboard.press("Control+Shift+Enter"); await pg.wait_for_timeout(150)
    check(tag + ": Ctrl+Shift+Enter adds a bar line", (await val()).endswith("again\n") and await pg.locator(".bl").count() == n0 + 2)
    b = await val()
    await pg.click("#barBtn"); await pg.click('.seg button:has-text("Since Reset")'); await pg.click(".bmGo"); await pg.wait_for_timeout(150)
    c1 = (await pg.inner_text(".times .w")).split(" · ")[0]
    await pg.click("#barBtn"); await pg.click(".bmOff"); await pg.click("#barBtn"); await pg.click(".bmGo"); await pg.wait_for_timeout(150)
    check(tag + ": turning Bar Mode off and on keeps the bar count", (await pg.inner_text(".times .w")).split(" · ")[0] == c1, c1)
    await pg.click("#barBtn"); await pg.click("text=Reset Count to 0"); await pg.click(".bmGo"); await pg.wait_for_timeout(150)
    check(tag + ": Reset Count to 0", (await pg.inner_text(".times .w")).startswith("Bars 0"))
    await pg.click("#barBtn"); await pg.click(".bmOff"); await pg.wait_for_timeout(150)
    await pg.evaluate("writer.focus(); writer.setSelectionRange(0, 0)"); await pg.keyboard.press("Delete")
    check(tag + ": turning Bar Mode off unlocks everything", await val() == b[1:], (await val())[:10])

    # two pages per note: Lyrics and Thinking
    lyr = await val()
    await pg.click("#pgThink"); await pg.wait_for_timeout(100)
    check(tag + ": the Thinking page starts empty, the keyboard stays", await val() == "" and await pg.evaluate("document.activeElement.id") == "writer")
    await pg.keyboard.type("what if the hook is slower"); await pg.wait_for_timeout(100)
    await pg.click("#pgMain"); await pg.wait_for_timeout(100)
    check(tag + ": Lyrics is as it was", await val() == lyr)
    await pg.keyboard.press("Control+j"); await pg.wait_for_timeout(100)
    check(tag + ": Ctrl+J flips to Thinking", await val() == "what if the hook is slower" and await pg.evaluate("document.getElementById('scr-note').classList.contains('thinking')"))
    await pg.click("#barBtn"); await pg.click(".bmGo"); await pg.wait_for_timeout(150)
    await pg.keyboard.press("Control+End"); await pg.keyboard.type(" ok;;"); await pg.wait_for_timeout(150)
    check(tag + ": on Thinking, ;; stays as text and nothing seals", (await val()).endswith("ok;;") and await pg.locator(".bl").count() == 0)
    await pg.click("#barBtn"); await pg.click(".bmOff"); await pg.wait_for_timeout(150)
    saved = await pg.evaluate("JSON.parse(localStorage.getItem('roundLoopNotes_v1')).notes.find(n=>n.think)")
    check(tag + ": both pages are saved in the one note", saved and saved["think"].startswith("what if") and saved["text"] == lyr)
    await pg.click("#pgMain"); await pg.wait_for_timeout(100)

    # the Reference page: paste, lock, tap lines to mark your place
    await pg.click("#pgRef"); await pg.wait_for_timeout(100)
    check(tag + ": Reference starts empty with Paste Text", await pg.is_visible(".refEmpty button") and await pg.evaluate("getComputedStyle(writer).visibility") == "hidden")
    await pg.click(".refEmpty button"); await pg.wait_for_timeout(100)
    await pg.fill("#refEdit", "Line one of the draft\nLine two\n\nLine four"); await pg.click("#refLock"); await pg.wait_for_timeout(100)
    check(tag + ": locked, the text shows as lines", await pg.locator(".refLn").count() == 4 and await pg.locator("#refEdit").count() == 0)
    await pg.locator(".refLn").nth(1).click(); await pg.wait_for_timeout(50)
    check(tag + ": one tap marks a line done and here", await pg.evaluate("document.querySelectorAll('.refLn')[1].className") == "refLn mDone here")
    await pg.locator(".refLn").nth(3).click(); await pg.locator(".refLn").nth(3).click(); await pg.wait_for_timeout(50)
    check(tag + ": two taps mark come back, and here moves", await pg.evaluate("document.querySelectorAll('.refLn')[3].className") == "refLn mBack here" and "here" not in await pg.evaluate("document.querySelectorAll('.refLn')[1].className"))
    await pg.locator(".refLn").nth(2).click(); await pg.wait_for_timeout(50)
    check(tag + ": a blank line can't be marked", await pg.evaluate("document.querySelectorAll('.refLn')[2].className") == "refLn blank")
    await pg.click("#pgMain"); await pg.wait_for_timeout(100)
    check(tag + ": Lyrics is untouched by Reference", await val() == lyr and await pg.is_hidden("#refView"))
    await pg.click("#pgRef"); await pg.wait_for_timeout(100)
    check(tag + ": marks are still there", await pg.locator(".refLn.mDone").count() == 1 and await pg.locator(".refLn.mBack.here").count() == 1)
    await pg.click(".refHead button"); await pg.wait_for_timeout(50)
    await pg.evaluate("const t=document.getElementById('refEdit'); t.value='New first line\\n'+t.value; t.dispatchEvent(new Event('input'))"); await pg.click("#refLock"); await pg.wait_for_timeout(100)
    check(tag + ": after an edit the marks stay on the same words", await pg.evaluate("[...document.querySelectorAll('.refLn')].map(d=>d.className).join('|')") == "refLn|refLn|refLn mDone|refLn blank|refLn mBack here")
    await pg.reload(); await pg.wait_for_timeout(400)
    check(tag + ": after reopening, Reference and its marks are kept", await pg.is_visible("#refView") and await pg.locator(".refLn.mBack.here").count() == 1)
    saved = await pg.evaluate("JSON.parse(localStorage.getItem('roundLoopNotes_v1')).notes.find(n=>n.ref)")
    check(tag + ": saved in the same note, Lyrics and Thinking kept", saved and saved["ref"].startswith("New first line") and saved["text"] == lyr and saved["think"].startswith("what if"))
    await pg.click("#pgMain"); await pg.wait_for_timeout(100)

    # one clock: no separate Wall line outside Bar Mode; typing starts the clock by itself
    check(tag + ": one clock (no Wall line outside Bar Mode)", not await pg.is_visible(".times .w"))
    await pg.evaluate("document.getElementById('resetBtn').click()"); await pg.click(".acard button.danger"); await pg.wait_for_timeout(100)
    await pg.click("#writer"); await pg.keyboard.press("Control+End"); await pg.keyboard.type(" living water"); await pg.wait_for_timeout(1300)
    check(tag + ": typing starts the clock without pressing play", (await pg.text_content("#activeT")) != "00:00:00", await pg.text_content("#activeT"))

    check(tag + ": the clock runs at 16 wpm by default", await pg.input_value("#wpmFloor") == "16", await pg.input_value("#wpmFloor"))
    # the clock is laid brick by brick: a second counts only if the last 5 s were at or above the speed floor
    await pg.evaluate("const f=document.getElementById('wpmFloor'); f.value='60'; f.dispatchEvent(new Event('input'))")
    await pg.evaluate("document.getElementById('resetBtn').click()"); await pg.click(".acard button.danger"); await pg.wait_for_timeout(100)
    await pg.click("#writer"); await pg.keyboard.press("Control+End"); await pg.keyboard.type(" slowly", delay=650); await pg.wait_for_timeout(300)
    check(tag + ": typing below the speed floor lays no seconds", await pg.text_content("#activeT") == "00:00:00", await pg.text_content("#activeT"))
    await pg.keyboard.type(" and now the words pour out of me like living water flowing " * 5, delay=18); await pg.wait_for_timeout(300)
    t1 = await pg.text_content("#activeT")
    check(tag + ": typing at or above the floor lays seconds", t1 >= "00:00:02", t1)
    await pg.wait_for_timeout(2600); a1 = await pg.text_content("#activeT"); await pg.wait_for_timeout(2000)
    check(tag + ": two seconds without a key stops the clock", await pg.text_content("#activeT") == a1, a1)

    # the speed test: a fixed passage, the best sprint sets the floor at 70%
    await pg.evaluate("window.LW_SPEED_TEST_SECS=3")
    await pg.click("#noteMenu"); await pg.click('.acard button:has-text("Settings")'); await pg.wait_for_timeout(150)
    check(tag + ": Settings shows the speed floor", await pg.is_visible("#wpmFloor") and await pg.inner_text("#spMax") == "Not tested")
    await pg.click("#spGo"); await pg.wait_for_timeout(150)
    check(tag + ": the speed test shows Psalm 91", "secret place of the most High" in await pg.inner_text("#spText"))
    await pg.click("#spIn"); await pg.keyboard.type("He that dwelleth in the secret place of the most High shall abide", delay=15); await pg.wait_for_timeout(3600)
    res = await pg.inner_text("#spRes"); mx = await pg.evaluate("JSON.parse(localStorage.getItem('roundLoopMobile_v1')).speedMax")
    floor = await pg.input_value("#wpmFloor")
    check(tag + ": the test ends and keeps the sprint max", "wpm" in res and mx and mx > 0, res)
    check(tag + ": the floor becomes 70% of the max", floor == str(round(mx * 0.7)), (floor, mx))
    await pg.click("#spAgain"); await pg.click("#spIn"); await pg.keyboard.type("He that", delay=200); await pg.wait_for_timeout(3600)
    check(tag + ": a slower run keeps the best max", await pg.evaluate("JSON.parse(localStorage.getItem('roundLoopMobile_v1')).speedMax") == mx and await pg.input_value("#wpmFloor") == floor)
    await pg.click("#spClose"); await pg.click("#settingsDone"); await pg.wait_for_timeout(100)

    # the earlier books are one tap away, and the old book still starts at its own address
    await pg.click("#noteMenu"); await pg.click('.acard button:has-text("Settings")'); await pg.wait_for_timeout(150)
    check(tag + ": Settings lists the earlier books", await pg.is_visible('#earlier a[href="book.html"]') and await pg.is_visible('#earlier a[href="core/"]') and await pg.is_visible('#earlier a[href="bolw/"]'))
    await pg.evaluate("localStorage.setItem('tol-pages', JSON.stringify({keep: 'my old words'}))")
    old = await ctx.new_page(); await old.goto(url + "book.html")
    try: await old.wait_for_function("window.__bolwBoot && 'ok' in window.__bolwBoot", timeout=15000); started = True
    except Exception: started = False
    check(tag + ": the old book starts at book.html", started)
    check(tag + ": BOLW never touches the old book's writing", "tol-pages" in await pg.evaluate("Object.keys(localStorage).join(' ')"))
    check(tag + ": no errors", not errs, errs)
    await ctx.close()

async def main():
    url = serve(8861)
    async with async_playwright() as p:
        br = await launch(p)
        await run(br, url, True); await run(br, url, False)
        await br.close()
    print("\n" + ("ALL PASSED" if not FAILS else "%d FAILED: %s" % (len(FAILS), "; ".join(FAILS))))
    sys.exit(1 if FAILS else 0)

asyncio.run(main())
