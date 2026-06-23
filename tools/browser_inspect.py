from __future__ import annotations

import asyncio
import base64
import json
import urllib.request
from pathlib import Path
from typing import Any

import websockets


DEBUG_HOST = "http://127.0.0.1:9222"


def http_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def get_page() -> str:
    tabs = http_json(f"{DEBUG_HOST}/json")
    pages = [tab for tab in tabs if tab.get("type") == "page" and tab.get("webSocketDebuggerUrl")]
    if not pages:
        raise RuntimeError("No debuggable browser page was found.")
    pages.sort(key=lambda tab: "127.0.0.1:8000" not in tab.get("url", ""))
    return pages[0]["webSocketDebuggerUrl"]


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self._next_id = 0

    async def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._next_id += 1
        call_id = self._next_id
        await self.ws.send(json.dumps({"id": call_id, "method": method, "params": params or {}}))
        while True:
            message = json.loads(await self.ws.recv())
            if message.get("id") == call_id:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    async def eval(self, expression: str) -> Any:
        result = await self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result.get("result", {}).get("value")


async def main() -> None:
    async with websockets.connect(get_page(), max_size=16 * 1024 * 1024) as ws:
        cdp = CDP(ws)
        await cdp.call("Page.enable")
        await cdp.call("Runtime.enable")
        info = await cdp.eval(
            """
            (() => {
              const rect = (selector) => {
                const el = document.querySelector(selector);
                if (!el) return null;
                const r = el.getBoundingClientRect();
                const cs = getComputedStyle(el);
                return {
                  display: cs.display,
                  gridTemplateColumns: cs.gridTemplateColumns,
                  width: Math.round(r.width),
                  height: Math.round(r.height),
                  left: Math.round(r.left),
                  top: Math.round(r.top)
                };
              };
              return {
                url: location.href,
                viewport: { width: innerWidth, height: innerHeight },
                devicePixelRatio,
                activeTab: document.querySelector('.tab-btn.active')?.textContent?.trim(),
                dealDesk: rect('.deal-desk'),
                jobRail: rect('.job-rail'),
                workspaceMain: rect('.workspace-main'),
                actionPanel: rect('.action-panel'),
                appShell: rect('.app-shell'),
                media1080: matchMedia('(max-width: 1080px)').matches,
                cssLinks: [...document.querySelectorAll('link[rel="stylesheet"]')].map((link) => link.href),
                bodyTextStart: document.body.innerText.slice(0, 300)
              };
            })()
            """
        )
        screenshot = await cdp.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True})
        out_dir = Path("tmp")
        out_dir.mkdir(exist_ok=True)
        out = out_dir / "browser-inspect.png"
        out.write_bytes(base64.b64decode(screenshot["data"]))
        print(json.dumps({"ok": True, "info": info, "screenshot": str(out)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
