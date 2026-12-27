"""Browser smoke test of the whole product with the offline model (CI job `e2e`).

    FAKE_LLM=1 uvicorn app.main:app --port 8766 &       (with the frontend built into frontend/out)
    python scripts/ui_smoke.py <screenshot folder> [--url http://localhost:8766]

1. A visitor: "Try it now as a guest" -> the guided tour -> the showcase app builds -> the "How to use"
   guide -> inside the generated app, "Fill in for me" signs in as the demo account -> "Getting started".
   Inside the clinic app: no "pay" button on a paid invoice, money in a currency, readable linked rows, a
   chart on the dashboard, the kanban board.
2. A registered user: sign up -> example prompt -> design review -> build -> draft preview -> the
   generated app (sign up inside it) -> a follow-up edit -> version 2.
Fails on any page error.
"""

import os
import sys

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

SP = sys.argv[1] if len(sys.argv) > 1 else "."
URL = sys.argv[sys.argv.index("--url") + 1] if "--url" in sys.argv else "http://localhost:8766"
errors = []


def skip_tour(page):
    """The workspace shows a guided tour on a first visit: close it before clicking underneath."""
    try:
        page.get_by_role("button", name="Skip tour").click(timeout=4000)
    except PlaywrightTimeout:
        print("no tour to skip (already seen in this browser)")


with sync_playwright() as p:
    chromium = os.environ.get("CHROMIUM_PATH")
    b = p.chromium.launch(executable_path=chromium) if chromium else p.chromium.launch()

    # -- 1. a guest ----------------------------------------------------------------------------------
    guest = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
    guest.on("pageerror", lambda e: errors.append(str(e)))
    guest.goto(URL)
    guest.get_by_role("button", name="Try it now as a guest").wait_for()
    # The guide is public, and its descriptions open on the start page after signing in.
    guest.get_by_role("link", name="Read the full guide").click()
    guest.get_by_role("heading", name="How to use VibeStack").wait_for(timeout=10000)
    guest.wait_for_timeout(500)
    broken = guest.evaluate("""async () => { const all = [...document.images]; all.forEach(i => i.loading = 'eager');
        await Promise.all(all.map(i => i.decode().catch(() => 0))); return all.filter(i => !i.naturalWidth).map(i => i.src) }""")
    assert not broken, f"pictures missing in the guide: {broken}"
    guest.screenshot(path=f"{SP}/g0-guide.png", full_page=True)
    guest.goto(URL)
    guest.screenshot(path=f"{SP}/g1-login.png")
    guest.get_by_role("button", name="Try it now as a guest").click()
    guest.get_by_text("Step 1 of").wait_for(timeout=15000)  # the tour starts by itself
    guest.screenshot(path=f"{SP}/g2-tour.png")
    guest.get_by_role("button", name="Next").click()
    guest.wait_for_timeout(400)
    guest.screenshot(path=f"{SP}/g3-tour-chat.png")
    skip_tour(guest)
    guest.get_by_text("Built and tested").first.wait_for(timeout=180000)
    guest.get_by_text("How to use your app").wait_for(timeout=30000)
    guest.get_by_role("link", name="Open in new tab").wait_for(timeout=60000)
    app = guest.frame_locator("iframe")
    app.get_by_role("button", name="Fill in for me").click(timeout=30000)
    guest.wait_for_timeout(300)
    guest.screenshot(path=f"{SP}/g4-ready-guide.png")
    app.get_by_role("button", name="Sign in").click()
    app.get_by_text("Getting started").wait_for(timeout=15000)
    guest.wait_for_timeout(800)
    guest.screenshot(path=f"{SP}/g5-generated-app.png")
    assert app.locator("svg[role=img]").count() >= 1, "the dashboard has no chart"
    inner = guest.frame(url=lambda u: "/preview/" in u)
    inner.evaluate("location.hash = '#/invoices'")
    paid = app.locator("tbody tr", has_text="paid").filter(has_not_text="open").first
    paid.wait_for(timeout=10000)
    assert paid.get_by_role("button", name="Pay", exact=True).count() == 0, "a paid invoice still offers pay"
    assert "$" in app.locator("tbody").inner_text(), "money is not shown in a currency"
    assert "Dr. " in app.locator("tbody").inner_text(), "linked rows have no readable name"
    # One record: its progress, what belongs to it, and the next step as a button.
    inner.evaluate("location.hash = '#/appointments'")
    app.get_by_role("button", name="Booked", exact=True).click()
    app.get_by_role("button", name="Check in", exact=True).first.wait_for(timeout=10000)
    app.locator("tbody tr").first.click()
    app.get_by_role("list", name="Progress").wait_for(timeout=10000)
    app.get_by_role("heading", name="Invoices").wait_for(timeout=10000)
    guest.screenshot(path=f"{SP}/g5a-record.png")
    app.get_by_role("button", name="Check in", exact=True).click()
    app.get_by_text("Check in: now checked in").wait_for(timeout=10000)
    app.get_by_role("button", name="Complete", exact=True).wait_for(timeout=10000)
    # See it as someone else: a patient cannot check anybody in.
    app.get_by_label("View as").locator("visible=true").select_option(index=1)
    app.get_by_text("You now see the app as a patient").wait_for(timeout=10000)
    inner.evaluate("location.hash = '#/appointments'")
    app.locator("tbody tr").first.wait_for(timeout=10000)
    assert app.get_by_role("button", name="Check in", exact=True).count() == 0, "a patient may check in"
    app.get_by_label("View as").locator("visible=true").select_option(index=0)
    app.get_by_text("You now see the app as an admin").wait_for(timeout=10000)
    inner.evaluate("location.hash = '#/appointments'")
    app.get_by_role("tab", name="▥ Board").click()
    app.get_by_text("checked in").first.wait_for(timeout=10000)
    guest.screenshot(path=f"{SP}/g5b-kanban.png")
    inner.evaluate("location.hash = '#/'")
    guest.get_by_role("button", name="What happened").click()
    guest.wait_for_timeout(300)
    guest.screenshot(path=f"{SP}/g6-what-happened.png")
    guest.get_by_role("button", name="Help").click()
    guest.get_by_role("button", name="What do these words mean?").click()
    guest.get_by_text("Plain-English glossary").wait_for()
    guest.screenshot(path=f"{SP}/g7-glossary.png")
    guest.context.close()

    # -- 2. a registered user ------------------------------------------------------------------------
    page = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.get_by_label("Email").fill("demo@example.com"); page.get_by_label("Password").fill("long-enough-pw")
    page.get_by_role("button", name="Create account", exact=True).click()
    # A ready-made app shows its architecture, access and rules before anything is built.
    page.get_by_role("button", name="Class booking with waitlist").click()
    gallery = page.get_by_role("dialog", name="Class booking with waitlist")
    gallery.get_by_role("tab", name="Architecture").click()
    gallery.get_by_role("img", name="Entity relationship diagram").wait_for(timeout=10000)
    page.screenshot(path=f"{SP}/v7-preset-architecture.png")
    gallery.get_by_role("tab", name="Who can do what").click()
    page.screenshot(path=f"{SP}/v7-preset-access.png")
    gallery.get_by_role("tab", name="Rules and tests").click()
    gallery.get_by_text("A full class has a waiting list that moves up").wait_for(timeout=10000)
    page.screenshot(path=f"{SP}/v7-preset-rules.png")
    gallery.get_by_role("tab", name="Overview").click()
    page.screenshot(path=f"{SP}/v7-preset.png")
    gallery.get_by_role("button", name="Close").click()
    page.screenshot(path=f"{SP}/v3-home-presets.png", full_page=True)
    page.get_by_role("tab", name="Describe your own").click()
    page.get_by_role("button", name="Hotel reservations").click()
    assert "overlapping dates" in page.get_by_label("Describe your app").input_value()
    page.get_by_label("Describe your app").fill(
        "A multi-agent orchestration backend. Users register agents with a role and a status, and task graphs that move "
        "from draft to running to done or failed. Execution logs belong to a task graph and stream live to a dashboard.")
    page.screenshot(path=f"{SP}/v3-home.png", full_page=True)
    page.get_by_role("button", name="Build it", exact=True).click()
    skip_tour(page)
    page.get_by_text("Version 1").wait_for()
    # Nothing is built before the user approves the Architect's design.
    page.get_by_role("button", name="Approve and build").wait_for(timeout=60000)
    page.screenshot(path=f"{SP}/v5-design-review.png", full_page=True)
    page.get_by_role("button", name="Approve and build").click()
    page.wait_for_timeout(2500)
    page.screenshot(path=f"{SP}/v3-building.png")
    page.get_by_role("radio", name="Engineer view").click()
    page.get_by_role("button", name="Live code").click()
    try:  # the Live code tab shows what the agents write, while they write it
        page.get_by_text("Design (JSON)").first.wait_for(timeout=20000)
        page.screenshot(path=f"{SP}/v5-live-code.png")
    except Exception:  # noqa: BLE001
        print("live code not seen (the build was faster)")
    page.get_by_role("button", name="App", exact=True).click()
    try:  # with the fast offline model the build may finish before the draft is shown
        page.get_by_text("Early draft: every screen already works").wait_for(timeout=20000)
        page.screenshot(path=f"{SP}/v4-draft.png")
    except Exception:  # noqa: BLE001
        print("draft preview not seen (the build was faster)")
    page.get_by_text("Built and tested").first.wait_for(timeout=180000)
    page.get_by_role("link", name="Open in new tab").wait_for(timeout=180000)
    app = page.frame_locator("iframe")
    app.get_by_text("No account? Create one").click(timeout=30000)
    app.get_by_label("Email").fill("me@example.com"); app.get_by_label("Password").fill("long-enough-1")
    app.get_by_role("button", name="Create account").click()
    app.get_by_text("Welcome to").wait_for(timeout=15000)
    page.wait_for_timeout(800)
    page.screenshot(path=f"{SP}/v3-live.png")
    page.get_by_label("Ask for a change").fill("add tags to posts")
    page.get_by_role("button", name="Send").click()
    page.get_by_text("Version 2").wait_for()
    page.get_by_role("button", name="Approve and build").click(timeout=60000)
    page.get_by_text("Built and tested").nth(1).wait_for(timeout=180000)
    page.get_by_role("button", name="Quality").click()
    page.screenshot(path=f"{SP}/v3-v2.png")

    print("page errors:", errors)
    b.close()
if errors:
    sys.exit(1)
