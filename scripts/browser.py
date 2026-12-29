"""Run the local upload-to-citation workflow in Chromium, through the same-origin proxy."""

import argparse
import re
import secrets
from pathlib import Path
from typing import Any
from uuid import uuid4

from playwright.sync_api import Page, expect, sync_playwright

AXE = Path("apps/web/node_modules/axe-core/axe.min.js")


def button(page: Page, name: str) -> Any:
    return page.get_by_role("button", name=name, exact=True)


def audit(page: Page, name: str) -> list[str]:
    if not page.evaluate("Boolean(window.axe)"):
        page.add_script_tag(path=AXE)
    failures = page.evaluate(
        """async()=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}});return r.violations.map(v=>v.id+" "+v.nodes.map(n=>n.target.join(",")).slice(0,6).join(" "))}"""
    )
    if failures:
        print("Accessibility", name, failures, flush=True)
    return [name + " " + str(f) for f in failures]


def offline_demo(page: Page) -> None:
    external: list[str] = []
    page.on("request", lambda r: external.append(r.url) if r.url.startswith("http") else None)
    page.goto(Path("docs/demo.html").resolve().as_uri())
    expect(page.locator("#back")).to_be_disabled()
    for number, choice in enumerate(("Complete", "Irrelevant", "Incomplete"), 1):
        expect(page.locator("#count")).to_have_text(f"{number} / 3")
        expect(page.locator("#excerpt")).to_be_hidden()
        button(page, "Irrelevant" if number == 1 else "Complete").click()
        expect(page.locator("#feedback")).to_contain_text("try again")
        expect(page.locator("mark")).to_be_visible()
        button(page, choice).click()
        expect(page.locator("#feedback")).to_contain_text("Correct.")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not audit(page, f"demo-{number}")
        page.locator("#next").click()
    expect(page.locator("#count")).to_have_text("1 / 3")
    assert not external, external
    page.close()


def workflow(
    url: str, out: Path, *, mobile: bool = False, setup_only: bool = False, generate: bool = True
) -> None:
    prefix = "mobile-" if mobile else ""
    out.mkdir(exist_ok=True, parents=True)
    email = "reader-" + uuid4().hex[:9] + "@example.org"
    password = secrets.token_urlsafe(24)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 390 if mobile else 1440, "height": 844 if mobile else 920},
            is_mobile=mobile,
            has_touch=mobile,
            locale="en-US",
            reduced_motion="reduce",
        )
        offline_demo(context.new_page())
        page = context.new_page()
        page.set_default_timeout(15000)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)[:150]))

        def capture(name: str) -> None:
            dismiss = button(page, "Dismiss notification")
            if dismiss.is_visible():
                dismiss.click()
            page.evaluate("document.fonts.ready")
            page.screenshot(path=out / (prefix + name + ".png"), animations="disabled")
            errors.extend(audit(page, name))
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), name
            print("Captured", prefix + name, flush=True)

        def nav(name: str) -> None:
            if mobile:
                button(page, "Open navigation").click()
            if name in ("Settings", "Library"):
                page.get_by_role("button", name=re.compile("^" + name)).first.click()
            else:
                button(page, name).click()

        def ask(q: str) -> None:
            prompt = page.get_by_role("textbox", name="Question", exact=True)
            prompt.fill(q)
            count = page.locator(".reply").count()
            button(page, "Send question").click()
            expect(page.locator(".reply")).to_have_count(count + 1, timeout=30000)
            expect(page.locator(".reply").last.locator(".answer-text")).to_be_visible(
                timeout=200000
            )

        try:
            page.goto(url)
            expect(button(page, "Sign in")).to_be_visible()
            capture("signin")
            button(page, "Create an account").click()
            page.get_by_label("Email address").fill(email)
            page.get_by_label("Password", exact=True).fill(password)
            button(page, "Create account").click()
            expect(page.locator(".start-upload")).to_be_visible(timeout=25000)
            capture("workspace")
            if setup_only:
                return
            page.locator(".start-sample").click()
            expect(button(page, "How long is the Ridge Trail?")).to_be_visible(timeout=90000)
            capture("sample")
            if generate:
                ask("How long is the Ridge Trail?")
                expect(page.locator(".answer-text").first).to_contain_text("8.4")
                trigger = page.locator(".citation").first
                trigger.focus()
                page.keyboard.press("Enter")
                expect(page.locator(".reader mark")).to_contain_text("8.4")
                closer = button(page, "Close" if mobile else "Close source")
                expect(closer).to_be_focused(timeout=2500)
                capture("citation")
                page.keyboard.press("Escape")
                expect(closer).to_be_hidden()
                expect(trigger).to_be_focused(timeout=2500)
                ask("What is the best time to visit it?")
                expect(page.locator(".answer-text").last).to_contain_text("June")
                page.locator(".tools").last.get_by_label("Helpful", exact=True).click()
                page.locator(".tools").last.get_by_label("Inspect retrieval").click()
                expect(page.get_by_text("Ranked passages")).to_be_visible()
                capture("retrieval")
                button(page, "Close").click()
                with page.expect_download() as download:
                    page.locator(".tools").first.get_by_label("Export Markdown").click()
                assert "v1" in download.value.path().read_text(encoding="utf8")
                page.reload()
                if mobile:
                    button(page, "Open navigation").click()
                page.locator(".chat-row .nav-button:visible").first.click()
                expect(page.locator(".reply")).to_have_count(2)
                capture("chat")
            nav("Library")
            expect(page.locator(".state.ready")).to_have_count(1)
            page.locator(".library input[type=file]").set_input_files(
                {
                    "name": "Field schedule.txt",
                    "mimeType": "text/plain",
                    "buffer": b"The research team meets at 9 am every Friday.",
                }
            )
            expect(page.locator(".state.ready")).to_have_count(2, timeout=45000)
            capture("library")
            page.locator(".doc-row").filter(has_text="Field schedule").get_by_text(
                "Ask", exact=True
            ).click()
            expect(page.locator(".scope-picker")).to_contain_text("Field schedule")
            nav("Evaluation")
            expect(page.locator(".charts")).to_be_visible()
            capture("dashboard")
            page.get_by_label("Misses only").check()
            capture("evaluation")
            page.locator(".case").first.click()
            expect(page.get_by_text("Expected passage ranks")).to_be_visible()
            button(page, "Close").click()
            nav("Settings")
            expect(page.get_by_text("Local only. Your questions", exact=False)).to_be_visible()
            button(page, "dark").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            capture("settings")
            button(page, "Close").click()
            button(page, "Back to chat").click()
            capture("dark")
            if generate:
                ask("When does the research team meet?")
                expect(page.locator(".answer-text").last).to_contain_text("Friday")
                nav("Library")
                schedule = page.locator(".doc-row").filter(has_text="Field schedule")
                schedule.get_by_label("Replace file").click()
                page.locator(".library input[type=file]").set_input_files(
                    {
                        "name": "Updated.txt",
                        "mimeType": "text/plain",
                        "buffer": b"The research team meets on Thursday at 2 pm.",
                    }
                )
                expect(schedule.locator("small").first).to_contain_text("v2")
                expect(schedule.locator(".state.ready")).to_be_visible(timeout=30000)
                button(page, "Back to chat").click()
                page.locator(".citation").first.click()
                expect(page.locator(".reader mark")).to_contain_text("Friday")
                button(page, "Close" if mobile else "Close source").click()
                nav("Library")
                schedule.get_by_label("Delete document").click()
                button(page, "Delete permanently").click()
                expect(schedule).to_have_count(0)
                button(page, "Back to chat").click()
                warning = page.get_by_role("alert").filter(has_text="A selected source was removed")
                expect(warning).to_be_visible()
                expect(button(page, "Send question")).to_be_disabled()
                expect(page.locator(".citation")).to_have_count(0)
                capture("stale")
                page.locator(".scope-warning").click()
                page.get_by_role("dialog").get_by_text("Entire library", exact=True).click()
                button(page, "Apply selection").click()
                expect(page.locator(".scope-warning")).to_have_count(0)
                button(page, "Temporary").click()
                ask("When does the visitor center open?")
                expect(page.locator(".answer-text").last).to_contain_text("7 am")
                capture("temporary")
                button(page, "Leave temporary chat").click()
                saved = context.request.get(url + "/api/v1/conversations").json()["items"]
                assert len(saved) == 2 and all("visitor center" not in c["title"] for c in saved)
        except Exception:
            page.screenshot(path=out / (prefix + "failure.png"))
            print("Page errors", errors, flush=True)
            raise
        finally:
            request = context.request
            token = request.get(url + "/api/v1/auth/csrf")
            if token.ok:
                result = request.delete(
                    url + "/api/v1/users/me",
                    headers={"X-CSRF-Token": token.json()["csrf_token"]},
                    data={"confirm": True, "password": password},
                )
                if not result.ok:
                    errors.append("Fixture account cleanup failed")
            context.close()
            browser.close()
            if errors:
                print("Review", errors, flush=True)
        assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:3000")
    parser.add_argument("--output", type=Path, default=Path("data/screenshots"))
    parser.add_argument("--mobile", action="store_true")
    parser.add_argument("--setup-only", action="store_true")
    parser.add_argument("--without-generation", action="store_true")
    args = parser.parse_args()
    workflow(
        args.url.rstrip("/"),
        args.output,
        mobile=args.mobile,
        setup_only=args.setup_only,
        generate=not args.without_generation,
    )
