"""Smoke-test the generated HTML with headless Chromium over loopback.

The test server automatically closes on success or failure. No account,
external network, desktop session or persistent browser profile is needed.
"""

import argparse
import functools
import json
import shutil
import threading
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


@contextmanager
def serve(file):
    path = file.resolve()
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(SimpleHTTPRequestHandler, directory=str(path.parent))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/{path.name}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def button(page, label):
    return page.get_by_role("button", name=label, exact=True)


def square(page, sq):
    return page.locator('[data-square="' + sq + '"]')


def move(page, uci, *, drag=False, touch=False):
    expect(page.locator(".board")).to_have_class("board playable")
    a = square(page, uci[:2])
    b = square(page, uci[2:4])
    if touch:
        a.tap()
        b.tap()
    elif drag:
        start, end = a.bounding_box(), b.bounding_box()
        p = start["x"] + start["width"] / 2, start["y"] + start["height"] / 2
        q = end["x"] + end["width"] / 2, end["y"] + end["height"] / 2
        page.mouse.move(*p)
        page.mouse.down()
        page.mouse.move(*q, steps=6)
        page.mouse.up()
    else:
        a.click()
        b.click()
    if len(uci) == 5:
        button(page, dict(q="퀸", r="룩", b="비숍", n="나이트")[uci[4]]).click()


def snapshot(page, folder, name, *, full=False):
    if not folder:
        return
    folder.mkdir(exist_ok=True, parents=True)
    page.screenshot(path=folder / (name + ".png"), full_page=full, animations="disabled")


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    box = page.locator(".board").bounding_box()
    assert box and abs(box["height"] - box["width"]) < 1
    assert page.locator(".square").count() == 64
    assert page.locator(".square .piece").count() >= 2
    assert page.evaluate("document.fonts.check('16px Pretendard')")


def start(browser, url, errors, network, w=1440, h=950):
    page = browser.new_page(
        viewport={"width": w, "height": h},
        device_scale_factor=1,
        is_mobile=w < 700,
        has_touch=w < 700,
        locale="ko-KR",
    )
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda req: network.append(req.url) if not req.url.startswith(url) else None)
    page.set_default_timeout(30000)
    page.goto(url)
    page.locator(".square").first.wait_for()
    page.evaluate("document.fonts.ready")
    # Once loaded, deliberately disconnect the browser from its server.
    page.context.set_offline(True)
    layout(page)
    return page


def standalone(browser, html):
    """Test a downloaded single file without a network, storage or sibling assets."""
    context = browser.new_context(offline=True, locale="ko-KR")
    try:
        context.add_init_script(
            """Object.defineProperty(window,'localStorage',{
                get(){throw new DOMException('Storage disabled','SecurityError')}
            })"""
        )
        errors = []
        requests = []
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda request: requests.append(request.url))
        page.set_content(html.read_text(encoding="utf8"))
        page.locator(".square").first.wait_for()
        page.evaluate("document.fonts.ready")
        layout(page)
        first = json.loads(page.locator("#collection").text_content())["items"][0]
        for step in first["decisions"]:
            move(page, step["move"])
        expect(page.locator(".turn-state")).to_contain_text("정답입니다")
        page.get_by_role("link", name="오프닝", exact=True).click()
        expect(page.locator(".response-note")).to_be_visible()
        assert not requests, requests
        assert not errors, errors
    finally:
        context.close()
    print("PASS: standalone file with network and local storage disabled", flush=True)


def practice_opening(page, item, reply, folder=None):
    button(page, "직접 두기").click()
    expect(page.locator(".drill .turn-state")).to_contain_text("이 둘 차례")
    expect(page.locator(".gallery")).to_be_hidden()
    assert item["title"] not in page.title()
    first = max(item["stats"], key=lambda row: row["count"])["lines"][0]["move"]
    move(page, first)
    expect(page.locator(".drill .turn-state")).to_contain_text("다른 수의 강약은 채점하지 않습니다")
    button(page, "힌트 보기").click()
    expect(page.locator(".hinted")).to_have_count(1)
    r = item["replies"][reply]["line"]
    line = [item["move"], *r[: min(6, len(r) - len(r) % 2)]]
    for i, uci in enumerate(line[::2]):
        move(page, uci)
        if i == 0 and folder:
            expect(page.locator(".board")).to_have_class("board playable")
            snapshot(page, folder, "rehearsal")
    expect(page.locator(".drill .turn-state")).to_contain_text("연습 완료")
    button(page, "다음 응수 연습").click()
    expect(page.locator(".drill .turn-state")).to_contain_text("이 둘 차례")
    button(page, "연구 카드로").click()
    expect(page.locator(".response-note")).to_have_text(
        item["replies"][(reply + 1) % len(item["replies"])]["note"]
    )


def exercise_all(page, puzzles, ideas, folder):
    # Follow the same UI paths as a reader. No application state is injected.
    page.get_by_role("link", name="퍼즐", exact=True).click()
    expect(page.locator("h1")).to_have_text(puzzles[0]["title"])
    expected = sum(x.get("sensitivity", {}).get("missed", False) for x in puzzles)
    page.get_by_label("퍼즐 모음 필터").select_option("missed")
    expect(page.locator(".catalog .card")).to_have_count(expected)
    page.get_by_label("퍼즐 모음 필터").select_option("all")
    fork_seen = False
    for i, item in enumerate(puzzles):
        if i:
            button(page, "다음 퍼즐로").click()
        expect(page.locator("h1")).to_have_text(item["title"])
        orientation = "a8" if item["side"] == "w" else "h1"
        expect(page.locator(".square").first).to_have_attribute("data-square", orientation)
        for step in item["decisions"]:
            move(page, step["move"])
        expect(page.locator(".turn-state")).to_contain_text("정답입니다")
        button(page, "깊이별 분석과 다른 수 보기").click()
        report = page.locator("dialog")
        if item.get("profile", {}).get("samples"):
            report.locator(".profiles summary").click()
            expect(report.locator(".profiles tbody tr")).to_have_count(4)
            report.get_by_label("비교할 실전 표본").select_option(index=1)
        if item.get("sensitivity"):
            report.locator(".conditions summary").click()
            expect(report.locator(".conditions tbody tr")).to_have_count(2)
            if item["sensitivity"].get("path"):
                expect(report.locator(".free-path button")).to_have_count(7)
                hits = sum(
                    s["pv"][0] == item["decisions"][0]["move"] for s in item["sensitivity"]["path"]
                )
                expect(report.locator(".free-path .matched")).to_have_count(hits)
                if item["sensitivity"]["missed"]:
                    report.locator(".free-path button").last.click()
                    expect(page.locator("h1")).to_contain_text("깊이 14 자유 탐색")
                    page.locator(".actions").get_by_text("돌아가기").click()
                    button(page, "깊이별 분석과 다른 수 보기").click()
        d = item["decisions"][0]
        if d.get("freeDefense"):
            report.locator(".all-defenses summary").click()
            expect(report.locator(".all-defenses .alts button")).to_have_count(d["screened"])
            report.locator(".all-defenses summary").click()
        report.locator(".previous-turn summary").click()
        expect(report.locator(".previous-turn .variation")).to_have_count(
            2 if item["lead"]["instead"] else 1
        )
        report.locator(".previous-turn summary").click()
        if item.get("sensitivity", {}).get("fork"):
            fork = report.locator(".fork-compare")
            fork.locator("summary").click()
            expect(fork.locator(".thumbnail")).to_have_count(2)
            assert (
                fork.locator("output").first.inner_text()
                != fork.locator("output").last.inner_text()
            )
            if not fork_seen:
                fork.scroll_into_view_if_needed()
                snapshot(page, folder, "fork")
                fork_seen = True
            button(fork, "비교 마지막 위치").click()
            expect(button(fork, "비교 마지막 위치")).to_be_disabled()
            button(fork, "비교 시작 위치").click()
            expect(fork.locator("output").first).to_have_text("출발 국면")
            fork.locator("summary").click()
        if item.get("mate"):
            report.locator(".mate-lines summary").click()
            report.locator(".mate-lines .variation").first.click()
            expect(page.locator("h1")).to_contain_text("메이트 검증 수순")
            page.locator(".actions").get_by_text("돌아가기").click()
        else:
            report.locator(".root-proof summary").click()
            report.locator(".root-proof .variation").click()
            expect(page.locator("h1")).to_contain_text("정답 제외 탐색")
            page.locator(".actions").get_by_text("돌아가기").click()
        layout(page)
        print("Solved", item["id"], flush=True)
    page.get_by_role("link", name="오프닝", exact=True).click()
    for i, item in enumerate(ideas):
        if i:
            button(page, "다음 오프닝으로").click()
        expect(page.locator("h1")).to_have_text(item["title"])
        for j, r in enumerate(item["replies"]):
            page.locator(".response-tabs button").nth(j).click()
            expect(page.locator(".response-note")).to_have_text(r["note"])
        button(page, "분석 보기").click()
        expect(page.locator(".stats")).to_have_count(len(item["stats"]))
        if i == 0:
            snapshot(page, folder, "opening-report")
        if item.get("comparison"):
            page.locator(".reentries summary").click()
            expect(page.locator(".reentries .variation")).to_have_count(len(item["replies"]))
            routes = [reply for reply in item["replies"] if reply.get("route")]
            expect(page.locator("dialog .route-proof")).to_have_count(len(routes))
            for n, reply in enumerate(routes):
                node = page.locator("dialog .route-proof").nth(n)
                expect(node.locator("a").last).to_have_attribute(
                    "href", "#book/" + "-".join(reply["route"]["history"])
                )
            page.locator(".reentries summary").click()
            page.locator(".compare summary").click()
            expect(page.locator(".compare .thumbnail")).to_have_count(2)
            expect(page.locator(".compare .pair-label").last).to_contain_text("최다 선택")
            button(page, "비교 한 수 후").click()
            if i == 0:
                page.locator(".compare").scroll_into_view_if_needed()
                snapshot(page, folder, "opening-compare")
            page.locator(".compare summary").click()
        if item.get("repeat", {}):
            if item["repeat"].get("danger"):
                page.locator("button.variation").filter(has_text="반박 수순").click()
                expect(page.locator("h1")).to_contain_text("주의할 수와 반박")
            else:
                page.locator("button.variation").filter(has_text="제안 수 고정").click()
                expect(page.locator("h1")).to_contain_text("제안 수 고정")
            page.locator(".actions").get_by_text("돌아가기").click()
        else:
            page.keyboard.press("Escape")
        layout(page)
        practice_opening(page, item, len(item["replies"]) - 1, folder if i == 0 else None)
        print("Studied", item["id"], flush=True)


def run(browser, url, folder, *, partial=False, all_items=False):
    errors = []
    network = []
    page = start(browser, url, errors, network)
    data = json.loads(page.locator("#collection").text_content())
    puzzles = [v for v in data["items"] if v["kind"] == "puzzle"]
    ideas = [v for v in data["items"] if v["kind"] == "opening"]
    first = puzzles[0]
    snapshot(page, folder, "puzzle")
    expect(page.locator("h1")).to_have_text(first["title"])
    before = page.locator(".square").first.get_attribute("data-square")
    button(page, "보드 뒤집기 (F)").click()
    assert page.locator(".square").first.get_attribute("data-square") != before
    page.keyboard.press("f")
    assert page.locator(".square").first.get_attribute("data-square") == before
    button(page, "보드 확대").click()
    expect(page.locator(".maximized")).to_have_count(1)
    page.keyboard.press("Escape")
    expect(page.locator(".maximized")).to_have_count(0)
    button(page, "저장하기").click()
    button(page, "FEN · PGN 내보내기").click()
    expect(page.locator("dialog textarea")).to_have_count(1)
    page.keyboard.press("Escape")
    button(page, "힌트 보기").click()
    expect(page.locator(".hint")).to_be_visible()
    button(page, "힌트 1/3").click()
    expect(page.locator(".hinted")).to_have_count(1)
    move(page, first["decisions"][0]["bait"])
    button(page, "반박 보기").click()
    expect(page.locator(".custom-zone")).to_be_visible()
    page.locator(".actions").get_by_text("돌아가기").click()
    for i, s in enumerate(first["decisions"]):
        move(page, s["move"], drag=i == 0)
    expect(page.locator(".turn-state")).to_contain_text("정답입니다")
    button(page, "깊이별 분석과 다른 수 보기").click()
    expect(page.locator(".medians").filter(has_text="첫 수를 고정한")).to_be_visible()
    snapshot(page, folder, "analysis")
    page.get_by_label("분석 깊이", exact=True).press("Home")
    expect(page.locator(".chart-row")).to_contain_text("깊이 5")
    panel = page.locator(".compare")
    panel.locator("summary").click()
    expect(panel.locator(".thumbnail")).to_have_count(2)
    expect(panel.locator(".last")).to_have_count(4)
    button(page, "비교 시작 위치").click()
    expect(panel.locator("output").first).to_have_text("출발 국면")
    button(page, "비교 한 수 후").click()
    assert panel.locator("output").first.inner_text() != panel.locator("output").last.inner_text()
    button(page, "비교 마지막 위치").click()
    expect(button(page, "비교 마지막 위치")).to_be_disabled()
    button(page, "얕은 탐색과 깊은 탐색").click()
    expect(panel.locator(".pair-label").last).to_contain_text("깊이 30")
    panel.scroll_into_view_if_needed()
    snapshot(page, folder, "compare")
    if first.get("split"):
        expect(panel.locator(".split button")).to_have_count(2)
        panel.locator(".split button").first.scroll_into_view_if_needed()
        snapshot(page, folder, "split")
        panel.locator(".split button").last.click()
        expect(page.locator(".custom-zone")).to_be_visible()
        page.locator(".actions").get_by_text("돌아가기").click()
        button(page, "깊이별 분석과 다른 수 보기").click()
    else:
        panel.locator("summary").click()
    button(page, "2번째 수").click()
    page.locator(".alternatives summary").click()
    expect(page.locator(".alternatives .alts button")).to_have_count(
        first["decisions"][1]["legal"] - 1
    )
    page.locator(".alternatives .alts button").first.click()
    expect(page.locator(".custom-zone")).to_be_visible()
    page.locator(".actions").get_by_text("돌아가기").click()
    button(page, "FEN · PGN 내보내기").click()
    expect(page.locator("dialog textarea")).to_have_count(2)
    with page.expect_download() as export:
        button(page, "분석 기보 PGN 저장").click()
    assert export.value.path().read_text(encoding="utf8") == first["pgn"]
    page.keyboard.press("Escape")
    page.get_by_role("link", name="보관함", exact=True).click()
    expect(page.locator(".library .card")).to_have_count(1)
    page.locator(".card-content").first.click()
    expect(page.locator("h1")).to_have_text(first["title"])
    button(page, "해답 보기").click()
    button(page, "해답 재생").click()
    expect(page.locator(".turn-state")).to_contain_text("해답 수순")
    button(page, "다시 풀기").click()
    expect(page.locator(".board")).to_have_class("board playable")
    page.get_by_role("link", name="사전", exact=True).click()
    expect(page.locator(".atlas h1")).to_have_text("시작 위치")
    square(page, "h8").focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowUp")
    expect(square(page, "h8")).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(square(page, "g8")).to_be_focused()
    square(page, "e2").focus()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    expect(square(page, "e4")).to_be_focused()
    expect(square(page, "e4")).to_have_accessible_name("e4 빈칸 이동 가능")
    page.keyboard.press("Enter")
    expect(page.locator(".path-strip")).to_contain_text("e4")
    button(page, "수순 초기화").click()
    page.get_by_label("오프닝 사전 검색").fill("시실리안")
    page.locator(".results button").first.click()
    expect(page.locator(".atlas h1")).to_contain_text("Sicilian")
    button(page, "수순 초기화").click()
    move(page, "e2e4")
    move(page, "c7c5", drag=True)
    expect(page.locator(".atlas h1")).to_contain_text("Sicilian")
    page.get_by_label("기보 표본 선택").select_option(index=0)
    if not partial:
        assert "0판" != page.locator(".frequency-head strong").text_content()
    layout(page)
    snapshot(page, folder, "dictionary")
    button(page, "내 수 검토").click()
    if not partial:
        expect(page.locator(".proposal")).to_contain_text("이미 있습니다")
    expect(page.locator(".proposal textarea")).to_have_count(0)
    if ideas:
        button(page, "연구판 예시 불러오기").click()
        command = (
            "python -m metal_puzzle lab propose --moves "
            + " ".join(ideas[0]["history"])
            + " --candidate "
            + ideas[0]["move"]
        )
        expect(page.get_by_label("검증 명령")).to_have_value(command)
        if not partial:
            expect(page.locator(".proposal")).to_contain_text("찾지 못했습니다")
        snapshot(page, folder, "proposal")
    page.keyboard.press("Escape")
    if ideas:
        page.get_by_role("link", name="오프닝", exact=True).click()
        expect(page.locator("h1")).to_have_text(ideas[0]["title"])
        layout(page)
        snapshot(page, folder, "opening")
        page.locator(".response-tabs button").nth(1).click()
        expect(page.locator(".response-note")).to_have_text(ideas[0]["replies"][1]["note"])
        button(page, "분석 보기").click()
        expect(page.locator(".stats")).to_have_count(len(ideas[0]["stats"]))
        page.get_by_text("이 위치를 사전에서 보기").click()
        expect(page.locator(".atlas")).to_be_visible()
        assert page.locator(".path-strip button").count() == len(ideas[0]["history"])
    page.evaluate("location.hash='#book/a2a4-h7h5-a4a5-h5h4-a5a6-h4h3-a6b7-h3g2'")
    expect(page.locator(".path-strip button")).to_have_count(8)
    for accept in (False, True):
        square(page, "b7").click()
        square(page, "a8").click()
        expect(button(page, "퀸")).to_be_focused()
        if accept:
            button(page, "나이트").press("Enter")
            expect(page.locator(".path-strip")).to_contain_text("bxa8=N")
        else:
            page.keyboard.press("Escape")
            expect(square(page, "b7")).to_be_focused()
    page.get_by_role("link", name="퍼즐", exact=True).click()
    if all_items:
        exercise_all(page, puzzles, ideas, folder)
        page.get_by_role("link", name="퍼즐", exact=True).click()
    button(page, "화면 설정").click()
    page.get_by_role("switch", name="다크 모드").click()
    page.get_by_role("switch", name="체스판 좌표 표시").click()
    page.keyboard.press("Escape")
    expect(page.locator(".rank")).to_have_count(0)
    snapshot(page, folder, "dark")
    page.close()
    for width, height in [(1280, 720), (900, 800), (768, 980), (390, 844), (320, 720)]:
        small = start(browser, url, errors, network, width, height)
        if width == 390:
            snapshot(small, folder, "mobile", full=True)
            for step in first["decisions"]:
                move(small, step["move"], touch=True)
            expect(small.locator(".turn-state")).to_contain_text("정답입니다")
            button(small, "깊이별 분석과 다른 수 보기").click()
            small.locator(".compare summary").click()
            expect(small.locator(".pair .thumbnail")).to_have_count(2)
            small.locator(".pair-controls").scroll_into_view_if_needed()
            assert small.locator(".modal-main").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            small.keyboard.press("Escape")
        if ideas:
            small.get_by_role("link", name="오프닝", exact=True).click()
            expect(small.locator(".theory")).to_be_visible()
            layout(small)
            if width in (320, 390):
                button(small, "직접 두기").tap()
                expect(small.locator(".drill")).to_be_visible()
                expect(small.locator(".compact-title")).to_be_hidden()
                expect(small.locator(".gallery")).to_be_hidden()
                layout(small)
                move(small, ideas[0]["move"], touch=True)
                expect(small.locator(".board")).to_have_class("board playable")
                if width == 390:
                    snapshot(small, folder, "mobile-drill", full=True)
                button(small, "수순 확인").tap()
                expect(small.locator(".theory")).to_be_visible()
                small.get_by_role("link", name="사전", exact=True).tap()
                button(small, "내 수 검토").tap()
                button(small, "연구판 예시 불러오기").tap()
                expect(small.get_by_label("검증 명령")).to_contain_text("--candidate")
                assert small.locator(".modal-main").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                small.keyboard.press("Escape")
                layout(small)
        small.close()
    assert partial or (len(ideas) >= 5 and len(puzzles) >= 10)
    assert not errors, errors
    assert not network, network
    print("PASS: board, moves, reports, downloads, offline navigation and 6 viewport sizes")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", type=Path, default=Path("studio/index.html"))
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    with serve(args.html) as url, sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            executable_path=shutil.which("chromium"),
            args=["--disable-dev-shm-usage"],
        )
        try:
            if not args.partial:
                standalone(browser, args.html)
            run(browser, url, args.screens, partial=args.partial, all_items=args.all)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
