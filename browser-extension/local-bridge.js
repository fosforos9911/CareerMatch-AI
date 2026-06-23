window.addEventListener("message", (event) => {
  if (event.source !== window || event.data?.source !== "qiuzhi-local-app") return;
  if (event.data.type !== "CONTINUE_LAST_IMPORT") return;

  chrome.runtime.sendMessage(
    {
      type: "CONTINUE_LAST_IMPORT",
      payload: event.data.payload || {},
    },
    (response) => {
      window.postMessage(
        {
          source: "qiuzhi-extension",
          type: "CONTINUE_LAST_IMPORT_RESULT",
          requestId: event.data.requestId,
          response: response || { ok: false, error: chrome.runtime.lastError?.message || "扩展无响应" },
        },
        "*",
      );
    },
  );
});
