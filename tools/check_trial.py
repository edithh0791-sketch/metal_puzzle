"""Local browser tests for the blind pilot. No responses are retained."""

import argparse
import json
import shutil
from pathlib import Path

from check_web import button, layout, move, serve, snapshot
from playwright.sync_api import expect, sync_playwright


def run(browser, url, folder, *, all_questions):
    errors = []
    network = []
    for slot, group, width in [(1, "A", 1360), (2, "B", 390), (61, "C", 1200)]:
        p = browser.new_page(
            viewport={"width": width, "height": 844},
            is_mobile=width < 600,
            has_touch=width < 600,
            locale="ko-KR",
        )
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.on("request", lambda req: network.append(req.url) if req.url != url else None)
        p.set_default_timeout(60000)
        p.goto(url)
        p.evaluate("document.fonts.ready")
        form = json.loads(p.locator("#trial").text_content())
        order = form["booklets"][str(slot)]["order"]
        p.context.set_offline(True)
        expect(button(p, "준비하기")).to_be_disabled()
        p.get_by_label("참여 번호").fill(str(slot))
        p.get_by_role("checkbox").check()
        button(p, "준비하기").click()
        for i, k in enumerate(order if all_questions else order[:1]):
            button(p, "문항 시작").click()
            layout(p)
            if not i:
                snapshot(p, folder, "trial-" + group, full=True)
            if group == "A":
                expect(p.locator(".hinted")).to_have_count(2)
                button(p, "좋은 수").click()
                expect(p.locator(".board")).to_have_count(0)
            if group == "B":
                if i == 0:
                    for u in form["items"][k]["line"][::2]:
                        move(p, u, touch=True)
                    expect(p.get_by_text("수순을 완성했습니다")).to_be_visible()
                else:
                    button(p, "그만 풀고 해설 보기").click()
            if group != "A":
                button(p, "다음 수").click()
                button(p, "이전 수").click()
            # Exercise the actual form. These synthetic clicks never go to a server.
            for label in p.locator(".trial-scale").all():
                label.locator("label").nth(2).click()
            p.get_by_label("아니요", exact=True).check()
            button(p, "응답 기록").click()
        if all_questions:
            with p.expect_download() as handle:
                button(p, "응답 파일 저장").click()
            data = json.loads(handle.value.path().read_text())
            assert data["trial"] == form["trial"] and data["group"] == group
            assert data["slot"] == slot and [r["item"] for r in data["rows"]] == order
            assert group != "B" or data["rows"][0]["end"] == "solved"
            handle.value.delete()
        p.close()
        print(group, "passed", flush=True)
    assert not errors, errors
    assert not network, network


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", type=Path, default=Path("studio/trial.html"))
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    with serve(args.html) as url, sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            executable_path=shutil.which("chromium"),
            args=["--disable-dev-shm-usage"],
        )
        try:
            run(browser, url, args.screens, all_questions=args.all)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
