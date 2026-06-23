const statusBox = document.getElementById("status");
const collectVisibleBtn = document.getElementById("collectVisibleBtn");
const openLocalBtn = document.getElementById("openLocalBtn");
const batchLimitInput = document.getElementById("batchLimit");

const DEFAULT_LOCAL_API = "http://127.0.0.1:8000";
let memoryStatus = null;

function setStatus(text) {
  statusBox.textContent = text;
}

function hasStorage() {
  return Boolean(globalThis.chrome?.storage?.local);
}

async function saveStatus(status) {
  memoryStatus = status;
  if (hasStorage()) {
    try {
      await chrome.storage.local.set({ jobImportStatus: status });
    } catch {
      // 即使扩展存储不可用，也保持弹窗可用。
    }
  }
}

async function loadStatus() {
  if (!hasStorage()) return memoryStatus;
  try {
    const data = await chrome.storage.local.get("jobImportStatus");
    return data.jobImportStatus || memoryStatus;
  } catch {
    return memoryStatus;
  }
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

function getLimit() {
  const value = Number(batchLimitInput.value || 10);
  return Math.max(1, Math.min(50, value));
}

function formatStatus(status) {
  if (!status) return "等待开始";
  const total = status.total || 0;
  const done = status.done || 0;
  const progress = total ? `进度：${done}/${total}\n` : "";
  const failed = status.failed?.length ? `\n失败链接：${status.failed.length} 个` : "";
  return `${progress}${status.message || "处理中..."}${failed}`;
}

async function refreshStatus() {
  const status = await loadStatus();
  setStatus(formatStatus(status));
}

async function startBatchImport() {
  const tab = await getActiveTab();
  const limit = getLimit();
  collectVisibleBtn.disabled = true;
  await saveStatus({
    running: true,
    phase: "start",
    done: 0,
    total: limit,
    message: "准备开始采集...",
  });
  await refreshStatus();

  chrome.runtime.sendMessage(
    {
      type: "START_BATCH_IMPORT",
      payload: { tabId: tab.id, limit },
    },
    async (response) => {
      if (chrome.runtime.lastError) {
        setStatus(`失败：${chrome.runtime.lastError.message}`);
      } else if (response && !response.ok) {
        setStatus(`失败：${response.error}`);
      }
      collectVisibleBtn.disabled = false;
      await refreshStatus();
    },
  );
}

collectVisibleBtn.addEventListener("click", async () => {
  try {
    await startBatchImport();
  } catch (error) {
    collectVisibleBtn.disabled = false;
    setStatus(`失败：${error.message}`);
  }
});

openLocalBtn.addEventListener("click", async () => {
  let url = DEFAULT_LOCAL_API;
  if (hasStorage()) {
    try {
      const data = await chrome.storage.local.get("localApiBase");
      url = data.localApiBase || url;
    } catch {
      // 使用默认地址。
    }
  }
  chrome.runtime.sendMessage({ type: "OPEN_LOCAL_APP", payload: { baseUrl: url } });
});

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type === "IMPORT_STATUS") {
    memoryStatus = message.status;
    setStatus(formatStatus(message.status));
    if (!message.status?.running) {
      collectVisibleBtn.disabled = false;
    }
  }
});

setInterval(refreshStatus, 1000);
refreshStatus();
