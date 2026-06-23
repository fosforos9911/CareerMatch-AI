from __future__ import annotations

import asyncio
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import websockets


DEBUG_HOST = "http://127.0.0.1:9222"
APP_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def http_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def get_or_create_page() -> str:
    tabs = http_json(f"{DEBUG_HOST}/json")
    for tab in tabs:
        if tab.get("type") == "page" and tab.get("webSocketDebuggerUrl"):
            return tab["webSocketDebuggerUrl"]
    tab = http_json(f"{DEBUG_HOST}/json/new?{APP_URL}")
    return tab["webSocketDebuggerUrl"]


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

    async def eval(self, expression: str, await_promise: bool = True) -> Any:
        result = await self.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": True,
            },
        )
        remote = result.get("result", {})
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return remote.get("value")


async def wait_for(cdp: CDP, expression: str, timeout: float = 10) -> Any:
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = await cdp.eval(expression)
        if value:
            return value
        await asyncio.sleep(0.25)
    raise TimeoutError(expression)


async def main() -> None:
    ws_url = get_or_create_page()
    async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
        cdp = CDP(ws)
        await cdp.call("Page.enable")
        await cdp.call("Runtime.enable")
        await cdp.call("Page.navigate", {"url": APP_URL})
        await wait_for(cdp, "document.readyState === 'complete'")

        await cdp.eval("""document.querySelector('[data-tab="workspacePage"]').click()""")
        await wait_for(cdp, """document.querySelector('#workspacePage').classList.contains('active')""")

        sample_jd = """AI应用开发工程师
测试公司
职位描述：负责 LLM 应用、RAG 知识库、Agent 工作流、FastAPI 后端接口开发。
任职要求：熟悉 Python、FastAPI、OpenAI/DeepSeek API、SQL，了解向量检索，1-3 年经验，本科以上。"""
        await cdp.eval(
            f"""
            document.querySelector('#job_title').value = 'AI应用开发工程师';
            document.querySelector('#company_name').value = '测试公司';
            document.querySelector('#job_raw').value = {json.dumps(sample_jd, ensure_ascii=False)};
            document.querySelector('#job_raw').dispatchEvent(new Event('input', {{ bubbles: true }}));
            """
        )
        await cdp.eval("""document.querySelector('#analyzeSelectedBtn').click()""")
        await wait_for(cdp, """document.querySelector('.result-block .score')?.textContent.includes('分')""", timeout=15)

        text = await cdp.eval(
            """
            ({
              score: document.querySelector('.result-block .score')?.textContent || '',
              title: document.querySelector('.result-block h2')?.textContent || '',
              greeting: document.querySelector('.greeting p')?.textContent || ''
            })
            """
        )

        screenshot = await cdp.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True})
        out_dir = Path("tmp")
        out_dir.mkdir(exist_ok=True)
        (out_dir / "browser-smoke.png").write_bytes(base64.b64decode(screenshot["data"]))
        print(json.dumps({"ok": True, "result": text, "screenshot": str(out_dir / "browser-smoke.png")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
