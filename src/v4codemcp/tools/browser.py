from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import httpx

from ..security import resolve_cwd_path, validate_url_host


def _validate_local_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or not validate_url_host(parsed.hostname):
        raise ValueError("Only localhost URLs are allowed")


async def browser_open(url: str) -> dict[str, object]:
    _validate_local_url(url)
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        async with client.stream("GET", url) as response:
            status_code = response.status_code
    return {"url": url, "available": 200 <= status_code < 300, "status_code": status_code}


async def take_screenshot(root: Path, url: str, output_path: str) -> dict[str, str]:
    _validate_local_url(url)
    target = resolve_cwd_path(output_path, root, for_write=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target = resolve_cwd_path(target, root, for_write=True)
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page()
            async def local_requests_only(route):
                request_url = urlparse(route.request.url)
                if request_url.hostname and validate_url_host(request_url.hostname) and request_url.scheme in {"http", "https"}:
                    await route.continue_()
                else:
                    await route.abort()

            await page.route("**/*", local_requests_only)
            await page.goto(url, wait_until="domcontentloaded", timeout=15_000)
            await page.screenshot(path=str(target))
        finally:
            await browser.close()
    return {"path": target.relative_to(root).as_posix()}
