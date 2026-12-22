"""Produce an A4 booklet locally and reject clipped or illegal layouts."""

import argparse
import shutil
from pathlib import Path

from check_web import serve
from playwright.sync_api import sync_playwright


def export(html: Path, target: Path, *, screens=None):
    target.parent.mkdir(exist_ok=True, parents=True)
    errors = []
    with serve(html) as url, sync_playwright() as driver:
        browser = driver.chromium.launch(
            headless=True,
            executable_path=shutil.which("chromium"),
            args=["--disable-dev-shm-usage"],
        )
        try:
            page = browser.new_page(viewport={"width": 1120, "height": 1260})
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on(
                "request",
                lambda r: errors.append(r.url)
                if r.url.startswith("http") and r.url.split("#", 1)[0] != url
                else None,
            )
            page.emulate_media(media="print")
            page.set_default_timeout(120000)
            page.goto(url + "#print")
            page.context.set_offline(True)
            page.wait_for_selector(".printed-sources")
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.fonts.check('700 16px Pretendard')")
            result = page.evaluate("""()=>{
              const nodes=Array.from(document.querySelectorAll('.sheet'));
              const overflowing=[];
              for (const el of nodes){
                const area=el.querySelector('.sheet-body');
                const upper=area.getBoundingClientRect();
                const footer=el.querySelector('.paper-footer').getBoundingClientRect();
                const outside=[...area.querySelectorAll('figure, p, span, strong, small, h2, b, a')].filter(e=>{
                  const r=e.getBoundingClientRect();
                  return r.right>upper.right+2 || r.bottom>upper.bottom+2 || r.left<upper.left-7;
                });
                if(el.scrollHeight>el.clientHeight+1||area.scrollHeight>area.clientHeight+1||
                   el.scrollWidth>el.clientWidth+1||outside.length||footer.top<upper.bottom+10)
                   overflowing.push([el.dataset.page,area.clientHeight,area.scrollHeight,
                                     outside.slice(0,3).map(e=>e.textContent)]);
              }
              const data=JSON.parse(document.getElementById('collection').textContent);
              const count=k=>data.items.filter(x=>x.kind===k).length;
              return {pages:nodes.length,expected:2+2*Math.ceil(count('puzzle')/2)+count('opening'),
                      puzzles:count('puzzle'),boards:document.querySelectorAll('.paper-board').length,overflowing}
            }""")
            print(result, flush=True)
            assert not errors, errors
            assert result["pages"] == result["expected"]
            if screens:
                screens.mkdir(exist_ok=True, parents=True)
                for query in (
                    "print-cover",
                    "print-prompt",
                    "print-solution",
                    "print-theory",
                    "printed-sources",
                ):
                    page.locator(".sheet:has(." + query + ")").first.screenshot(
                        path=screens / (query + ".png")
                    )
            assert not result["overflowing"], "Text or diagram outside A4 page"
            page.pdf(
                path=target,
                prefer_css_page_size=True,
                print_background=True,
                outline=True,
                tagged=True,
                display_header_footer=False,
            )
            print(target, target.stat().st_size, "bytes")
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", type=Path, default=Path("studio/index.html"))
    parser.add_argument("--pdf", type=Path, default=Path("studio/metal-puzzle.ko.pdf"))
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    export(args.html, args.pdf, screens=args.screens)


if __name__ == "__main__":
    main()
