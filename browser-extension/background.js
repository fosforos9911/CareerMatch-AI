const LOCAL_API_PORTS = [8000, 8001, 8002, 8003, 8004, 8005, 8006, 8007, 8008, 8009, 8010];
const DETAIL_DELAY_MS = 2600;
const LOCAL_APP_WIDTH = 1440;
const LOCAL_APP_HEIGHT = 1000;
const DEFAULT_CONTINUE_LIMIT = 10;

async function setJobStatus(status) {
  try {
    await chrome.runtime.sendMessage({ type: "IMPORT_STATUS", status });
  } catch {
    // Popup may be closed; storage is the persistent progress channel.
  }
  if (!globalThis.chrome?.storage?.local) return;
  try {
    await chrome.storage.local.set({ jobImportStatus: status });
  } catch {
    // Status reporting must not block import.
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function withTimeout(promise, ms, message) {
  return Promise.race([
    promise,
    new Promise((_, reject) => {
      setTimeout(() => reject(new Error(message)), ms);
    }),
  ]);
}

function hasStorage() {
  return Boolean(globalThis.chrome?.storage?.local);
}

async function getCachedApiBase() {
  if (!hasStorage()) return "";
  try {
    const data = await chrome.storage.local.get("localApiBase");
    return data.localApiBase || "";
  } catch {
    return "";
  }
}

async function setCachedApiBase(baseUrl) {
  if (!hasStorage()) return;
  try {
    await chrome.storage.local.set({ localApiBase: baseUrl });
  } catch {
    // cache failure should not block import
  }
}

async function getImportSession() {
  if (!hasStorage()) return null;
  try {
    const data = await chrome.storage.local.get("lastImportSession");
    return data.lastImportSession || null;
  } catch {
    return null;
  }
}

async function saveImportSession(session) {
  if (!hasStorage()) return;
  try {
    await chrome.storage.local.set({ lastImportSession: session });
  } catch {
    // session memory should not block import
  }
}

function workspaceUrl(baseUrl) {
  const separator = baseUrl.includes("?") ? "&" : "?";
  return `${baseUrl}/${separator}from=extension&t=${Date.now()}`;
}

async function openLocalApp(baseUrl) {
  const targetUrl = workspaceUrl((baseUrl || "http://127.0.0.1:8000").replace(/\/+$/, ""));
  const tabs = await chrome.tabs.query({});
  const existing = tabs.find((tab) => /^http:\/\/127\.0\.0\.1:(800\d|8010)\//.test(tab.url || ""));

  if (existing?.id) {
    await chrome.tabs.update(existing.id, { active: true, url: targetUrl });
    if (existing.windowId != null) {
      await chrome.windows.update(existing.windowId, {
        focused: true,
        width: LOCAL_APP_WIDTH,
        height: LOCAL_APP_HEIGHT,
        state: "normal",
      });
    }
    return existing.id;
  }

  const win = await chrome.windows.create({
    url: targetUrl,
    type: "normal",
    focused: true,
    width: LOCAL_APP_WIDTH,
    height: LOCAL_APP_HEIGHT,
  });
  return win.tabs?.[0]?.id;
}

async function checkHealth(baseUrl) {
  try {
    const response = await withTimeout(
      fetch(`${baseUrl}/api/health`, { method: "GET", cache: "no-store" }),
      2500,
      `${baseUrl} health timeout`,
    );
    if (!response.ok) return false;
    const data = await response.json().catch(() => ({}));
    return data.ok === true && data.service === "job-match-agent";
  } catch {
    return false;
  }
}

async function discoverLocalApiBase() {
  const cached = await getCachedApiBase();
  if (cached && await checkHealth(cached)) {
    return cached;
  }

  for (const port of LOCAL_API_PORTS) {
    const baseUrl = `http://127.0.0.1:${port}`;
    await setJobStatus({
      running: true,
      phase: "discover_api",
      done: 0,
      total: 0,
      message: `正在探测本地系统：${baseUrl}`,
    });
    if (await checkHealth(baseUrl)) {
      await setCachedApiBase(baseUrl);
      return baseUrl;
    }
  }
  throw new Error(`未找到本地系统。已扫描端口：${LOCAL_API_PORTS.join("、")}。请确认 FastAPI 服务已启动。`);
}

function normalize(text) {
  return (text || "").replace(/\u00a0/g, " ").replace(/[ \t]+/g, " ").trim();
}

function collectJobLinks(limit) {
  const normalizeLocal = (text) => (text || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
  const absUrl = (href) => {
    try {
      return new URL(href, location.href).href;
    } catch {
      return location.href;
    }
  };
  const pick = (root, selectors) => {
    for (const selector of selectors) {
      const el = root.querySelector(selector);
      const text = normalizeLocal(el?.innerText || el?.textContent || "");
      if (text) return text;
    }
    return "";
  };
  const cardSelectors = [
    ".job-card-wrapper",
    ".job-card-body",
    ".job-list-box li",
    ".job-primary",
    "[class*='job-card']",
    "[class*='job-item']",
    "[class*='job-primary']",
  ];
  const linkSelectors = [
    "a[href*='job_detail']",
    "a[href*='/job_detail/']",
    "a[href*='/web/geek/job']",
    "a[href*='/job/']",
  ];
  const cards = [...document.querySelectorAll(cardSelectors.join(","))]
    .filter((el) => normalizeLocal(el.innerText || el.textContent || "").length > 20);
  const unique = new Map();

  for (const card of cards) {
    const linkEl = card.querySelector(linkSelectors.join(","));
    if (!linkEl) continue;
    const url = absUrl(linkEl.getAttribute("href"));
    const rawText = normalizeLocal(card.innerText || card.textContent || "");
    const title = pick(card, [".job-name", ".job-title", ".name", "[class*='job-name']", "[class*='job-title']"])
      || normalizeLocal(linkEl.innerText || linkEl.textContent || "")
      || rawText.split(" ").slice(0, 8).join(" ");
    const companyName = pick(card, [".company-name", ".company-text", "[class*='company-name']", "[class*='company']"]);
    unique.set(url, { url, title, company_name: companyName, raw_text: rawText, source: "boss_list_card" });
    if (unique.size >= limit) break;
  }

  if (!unique.size && location.href.includes("zhipin.com")) {
    unique.set(location.href, {
      url: location.href,
      title: pick(document, [".job-name", ".job-title", "h1", "[class*='job-name']", "[class*='job-title']"]) || document.title,
      company_name: pick(document, [".company-name", ".company-text", "[class*='company-name']", "[class*='company']"]),
      raw_text: normalizeLocal(document.body.innerText || document.body.textContent || "").slice(0, 8000),
      source: "boss_current_page",
    });
  }

  return [...unique.values()];
}

async function warmUpBossList() {
  const sleepLocal = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const root = document.scrollingElement || document.documentElement;
  const startTop = root.scrollTop;
  for (let index = 0; index < 3; index += 1) {
    root.scrollTo({ top: root.scrollHeight, behavior: "smooth" });
    await sleepLocal(900);
    root.scrollTo({ top: Math.max(0, root.scrollHeight * 0.55), behavior: "smooth" });
    await sleepLocal(500);
  }
  root.scrollTo({ top: startTop, behavior: "smooth" });
  await sleepLocal(400);
  return {
    height: root.scrollHeight,
    cards: document.querySelectorAll(".job-card-wrapper,.job-card-body,.job-list-box li,.job-primary,[class*='job-card'],[class*='job-item']").length,
  };
}

function extractDetailJob(fallback = {}) {
  const normalizeLocal = (text) => (text || "").replace(/\u00a0/g, " ").replace(/[ \t]+/g, " ").trim();
  const normalizeLines = (text) =>
    (text || "")
      .replace(/\u00a0/g, " ")
      .split(/\n+/)
      .map((line) => normalizeLocal(line))
      .filter(Boolean)
      .join("\n");
  const readText = (root) => normalizeLines(root?.innerText || root?.textContent || "");
  const pick = (root, selectors) => {
    for (const selector of selectors) {
      const el = root.querySelector(selector);
      const text = normalizeLocal(el?.innerText || el?.textContent || "");
      if (text) return text;
    }
    return "";
  };
  const findHeaderIndex = (lines, headers) => lines.findIndex((line) => headers.some((header) => line.includes(header)));
  const sectionFromLines = (lines, headers, stopHeaders) => {
    const start = findHeaderIndex(lines, headers);
    if (start < 0) return "";
    const result = [];
    for (let index = start + 1; index < lines.length; index += 1) {
      const line = lines[index];
      if (stopHeaders.some((header) => line.includes(header))) break;
      result.push(line);
    }
    return result.join("\n").trim();
  };
  const closestReadableBlock = (node) => {
    let current = node;
    let best = node;
    while (current && current !== document.body) {
      const text = readText(current);
      if (text.length > readText(best).length && text.length < 14000) best = current;
      if (text.includes("职位描述") && (text.includes("任职要求") || text.includes("职位要求"))) return current;
      current = current.parentElement;
    }
    return best || document.body;
  };

  const descHeaders = ["职位描述", "岗位职责", "职责描述", "工作职责"];
  const reqHeaders = ["任职要求", "职位要求", "岗位要求", "技能要求", "技术要求", "任职资格"];
  const stopHeaders = [
    ...descHeaders,
    ...reqHeaders,
    "工作地点",
    "职位福利",
    "薪资",
    "公司介绍",
    "工商信息",
    "竞争力分析",
    "相似职位",
    "推荐职位",
  ];
  const detailSelectors = [
    ".job-detail",
    ".job-detail-box",
    ".job-detail-container",
    ".job-sec",
    ".job-sec-text",
    ".detail-content",
    ".job-detail-card",
    "[class*='job-detail']",
    "[class*='job-sec']",
    "[class*='detail-content']",
    "[class*='detail-box']",
  ];
  const headerTexts = [...document.querySelectorAll("body *")]
    .filter((el) => {
      const text = normalizeLocal(el.innerText || el.textContent || "");
      return [...descHeaders, ...reqHeaders].includes(text);
    })
    .map(closestReadableBlock)
    .map(readText)
    .filter((text) => text.length > 40);
  const candidates = [
    ...headerTexts,
    ...[...document.querySelectorAll(detailSelectors.join(","))].map(readText).filter((text) => text.length > 40),
    readText(document.body),
  ];

  let description = "";
  let requirement = "";
  for (const text of candidates) {
    const lines = text.split("\n").map(normalizeLocal).filter(Boolean);
    description = sectionFromLines(lines, descHeaders, stopHeaders);
    requirement = sectionFromLines(lines, reqHeaders, stopHeaders);
    if (description.length + requirement.length > 40) break;
  }

  const title = pick(document, [".job-name", ".job-title", ".name", "h1", "[class*='job-name']", "[class*='job-title']"])
    || fallback.title
    || document.title;
  const companyName = pick(document, [".company-name", ".company-text", "[class*='company-name']", "[class*='company']"])
    || fallback.company_name
    || "";
  const bodyFallback = readText(document.body).slice(0, 12000);
  const rawSections = [
    description ? `职位描述：\n${description}` : "",
    requirement ? `任职要求：\n${requirement}` : "",
  ].filter(Boolean).join("\n\n");

  return {
    title,
    company_name: companyName,
    raw_text: `${title}\n${companyName}\n${rawSections || bodyFallback}`,
    source: rawSections ? "boss_batch_detail_dom" : "boss_batch_detail_fallback",
    url: location.href,
  };
}

async function executeScript(tabId, func, args = []) {
  const [result] = await withTimeout(
    chrome.scripting.executeScript({
      target: { tabId },
      func,
      args,
    }),
    8000,
    "页面脚本注入超时，可能是当前页不是 BOSS 页面、页面未加载完成，或插件权限未生效。",
  );
  return result?.result;
}

async function postBatch(jobs, sourceUrl) {
  const baseUrl = await discoverLocalApiBase();
  const payload = {
      jobs,
      task: {
        search_url: sourceUrl || jobs[0]?.url || "",
        max_jobs: jobs.length,
        page_limit: 1,
        note: "boss extension batch detail import",
      },
    };
  await setJobStatus({
    running: true,
    phase: "posting",
    done: jobs.length,
    total: jobs.length,
    message: `正在发送到本地系统：${baseUrl}`,
  });
  try {
    const response = await fetch(`${baseUrl}/api/browser/ingest-batch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    await setCachedApiBase(baseUrl);
    return { ...data, baseUrl };
  } catch (error) {
    await setCachedApiBase("");
    throw new Error(`发送到本地系统失败：${baseUrl}。原因：${error.message}`);
  }
}

async function collectBatch({ tabId, limit, skipUrls = [], continueMode = false }) {
  await setJobStatus({ running: true, phase: "collect_links", done: 0, total: limit, message: "正在读取岗位链接..." });
  const sourceTab = await chrome.tabs.get(tabId);
  if (!sourceTab?.url?.includes("zhipin.com")) {
    throw new Error("上一次 BOSS 标签页不存在或不是 BOSS 页面，请先在 BOSS 搜索页使用插件抓取一次。");
  }
  await setJobStatus({
    running: true,
    phase: "collect_links",
    done: 0,
    total: limit,
    message: `正在读取岗位链接...\n当前页面：${sourceTab.url || ""}`,
  });
  await executeScript(tabId, warmUpBossList);
  const links = await executeScript(tabId, collectJobLinks, [Math.max(limit + skipUrls.length + 10, limit)]);
  const skipSet = new Set(skipUrls || []);
  const targets = (links || []).filter((item) => !skipSet.has(item.url)).slice(0, limit);
  if (!targets.length) {
    if ((links || []).length) {
      throw new Error("当前 BOSS 页面可见岗位都已经导入过了，请在 BOSS 页面刷新、滚动或翻页后再继续添加。");
    }
    throw new Error("没有读取到岗位链接，请确认当前页面是 BOSS 岗位列表或详情页。");
  }

  const jobs = [];
  const failed = [];
  await setJobStatus({
    running: true,
    phase: "links_ready",
    done: 0,
    total: targets.length,
    message: `已读取到 ${targets.length} 个岗位链接，开始逐个打开详情页。`,
  });

  for (let index = 0; index < targets.length; index += 1) {
    const item = targets[index];
    await setJobStatus({
      running: true,
      phase: "detail",
      done: index,
      total: targets.length,
      message: `正在采集 ${index + 1}/${targets.length}：${item.title || item.url}`,
    });

    let detailTab;
    try {
      detailTab = await withTimeout(
        chrome.tabs.create({ url: item.url, active: false }),
        8000,
        `打开详情页超时：${item.url}`,
      );
      await setJobStatus({
        running: true,
        phase: "detail_wait",
        done: index,
        total: targets.length,
        message: `已打开详情页，等待页面加载 ${Math.round(DETAIL_DELAY_MS / 1000)} 秒...\n${item.title || item.url}`,
      });
      await sleep(DETAIL_DELAY_MS);
      await setJobStatus({
        running: true,
        phase: "detail_extract",
        done: index,
        total: targets.length,
        message: `正在读取职位描述和任职要求...\n${item.title || item.url}`,
      });
      const job = await executeScript(detailTab.id, extractDetailJob, [item]);
      jobs.push(job || item);
      await setJobStatus({
        running: true,
        phase: "detail_done",
        done: index + 1,
        total: targets.length,
        message: `已完成 ${index + 1}/${targets.length}：${job?.title || item.title || item.url}`,
      });
    } catch (error) {
      failed.push({ url: item.url, error: error.message });
      jobs.push(item);
      await setJobStatus({
        running: true,
        phase: "detail_failed",
        done: index + 1,
        total: targets.length,
        message: `详情页读取失败，已使用列表卡片兜底。\n${item.title || item.url}\n原因：${error.message}`,
        failed,
      });
    } finally {
      if (detailTab?.id) {
        try {
          await chrome.tabs.remove(detailTab.id);
        } catch {}
      }
    }
  }

  await setJobStatus({ running: true, phase: "posting", done: jobs.length, total: targets.length, message: "正在发送到本地系统..." });
  const data = await withTimeout(
    postBatch(jobs, sourceTab.url),
    12000,
    "发送到本地系统超时，请确认 FastAPI 服务已启动且端口是 8000。",
  );
  await setJobStatus({
    running: false,
    phase: "done",
    done: jobs.length,
    total: targets.length,
    message: `完成：导入 ${data.data.jobs.length} 个岗位，失败 ${failed.length} 个，跳过 ${data.data.skipped} 个。`,
    failed,
  });
  const importedUrls = [...new Set([...(skipUrls || []), ...jobs.map((job) => job.url).filter(Boolean)])];
  await saveImportSession({
    sourceTabId: tabId,
    sourceUrl: sourceTab.url || "",
    importedUrls,
    lastLimit: limit,
    lastImportedAt: new Date().toISOString(),
  });
  await openLocalApp(data.baseUrl);
  return { ...data, importedUrls, continueMode };
}

async function continueLastImport(payload = {}) {
  const session = await getImportSession();
  if (!session?.sourceTabId) {
    throw new Error("没有上一批 BOSS 抓取记录，请先在 BOSS 页面使用插件抓取一次。");
  }
  let tab;
  try {
    tab = await chrome.tabs.get(session.sourceTabId);
  } catch {
    throw new Error("上一批 BOSS 标签页已经关闭，请重新打开 BOSS 搜索页并使用插件抓取一次。");
  }
  if (!tab?.url?.includes("zhipin.com")) {
    throw new Error("上一批标签页已经不是 BOSS 页面，请回到 BOSS 搜索页后重新抓取。");
  }
  if (tab.windowId != null) {
    await chrome.windows.update(tab.windowId, { focused: true, state: "normal" });
  }
  await chrome.tabs.update(tab.id, { active: true });
  const limit = Math.max(1, Math.min(50, Number(payload.limit || session.lastLimit || DEFAULT_CONTINUE_LIMIT)));
  return collectBatch({
    tabId: tab.id,
    limit,
    skipUrls: session.importedUrls || [],
    continueMode: true,
  });
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "START_BATCH_IMPORT") {
    sendResponse({ ok: true });
    collectBatch(message.payload).catch(async (error) => {
      await setJobStatus({ running: false, phase: "error", done: 0, total: 0, message: `失败：${error.message}` });
    });
    return true;
  }
  if (message?.type === "CONTINUE_LAST_IMPORT") {
    continueLastImport(message.payload).then(
      () => sendResponse({ ok: true }),
      async (error) => {
        await setJobStatus({ running: false, phase: "error", done: 0, total: 0, message: `失败：${error.message}` });
        sendResponse({ ok: false, error: error.message });
      },
    );
    return true;
  }
  if (message?.type === "OPEN_LOCAL_APP") {
    openLocalApp(message.payload?.baseUrl).then(
      () => sendResponse({ ok: true }),
      (error) => sendResponse({ ok: false, error: error.message }),
    );
    return true;
  }
  return false;
});
