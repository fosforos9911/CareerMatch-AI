const state = {
  jobs: [],
  matches: [],
  applications: [],
  crawlTasks: [],
  matchQueue: [],
  profileBundle: null,
  activeJobId: null,
  jobFilter: "all",
  recommendCursor: -1,
  sessionStartedAt: null,
};

const $ = (id) => document.getElementById(id);
const TEXT = window.QIUZHI_TEXT || {};

function splitItems(text) {
  return (text || "")
    .split(/[,\n;，、；]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || data.message || "请求失败");
  }
  return data;
}

function notify(message, type = "success") {
  const region = $("toastRegion");
  if (!region) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  region.appendChild(toast);
  window.setTimeout(() => toast.classList.add("leaving"), 2800);
  window.setTimeout(() => toast.remove(), 3400);
}

function setBusy(button, busy, label = "处理中...") {
  if (!button) return;
  if (busy) {
    button.dataset.originalText = button.textContent;
    button.textContent = label;
    button.disabled = true;
  } else {
    button.textContent = button.dataset.originalText || button.textContent;
    button.disabled = false;
  }
}

function switchTopTab(tabId) {
  document.querySelectorAll(".tab-btn").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === tabId);
  });
  document.querySelectorAll(".page").forEach((page) => {
    page.classList.toggle("active", page.id === tabId);
  });
}

function addProject(project = {}) {
  const template = $("projectTemplate");
  const node = template.content.firstElementChild.cloneNode(true);
  node.querySelector(".project-name").value = project.name || "";
  node.querySelector(".project-type").value = project.project_type || "";
  node.querySelector(".project-description").value = project.description || "";
  node.querySelector(".project-tech").value = (project.tech_stack || []).join("、");
  node.querySelector(".project-responsibilities").value = (project.responsibilities || []).join("\n");
  node.querySelector(".project-highlights").value = (project.highlights || []).join("\n");
  node.querySelector(".remove-project").addEventListener("click", () => node.remove());
  $("projects").appendChild(node);
}

function collectProfile() {
  const skills = [
    ...splitItems($("strong_skills").value).map((skill_name) => ({ skill_name, level: "strong" })),
    ...splitItems($("used_skills").value).map((skill_name) => ({ skill_name, level: "used" })),
  ];
  const projects = [...document.querySelectorAll(".project-item")].map((node) => ({
    name: node.querySelector(".project-name").value,
    project_type: node.querySelector(".project-type").value,
    description: node.querySelector(".project-description").value,
    tech_stack: splitItems(node.querySelector(".project-tech").value),
    responsibilities: splitItems(node.querySelector(".project-responsibilities").value),
    highlights: splitItems(node.querySelector(".project-highlights").value),
  }));

  return {
    name: $("name").value,
    education: $("education").value,
    major: $("major").value,
    work_years: $("work_years").value,
    target_role: $("target_role").value,
    expected_salary: $("expected_salary").value,
    current_status: $("current_status").value,
    summary: $("summary").value,
    skills,
    projects,
  };
}

function fillProfile(bundle) {
  const profile = bundle?.profile || {};
  $("name").value = profile.name || "";
  $("education").value = profile.education || "";
  $("major").value = profile.major || "";
  $("work_years").value = profile.work_years || "";
  $("target_role").value = profile.target_role || "AI 应用开发";
  $("expected_salary").value = profile.expected_salary || "";
  $("current_status").value = profile.current_status || "";
  $("summary").value = profile.summary || "";

  const strong = [];
  const used = [];
  (bundle?.skills || []).forEach((skill) => {
    if (skill.level === "strong") strong.push(skill.skill_name);
    else used.push(skill.skill_name);
  });
  $("strong_skills").value = strong.join("、");
  $("used_skills").value = used.join("、");

  $("projects").innerHTML = "";
  (bundle?.projects || []).forEach(addProject);
  if (!bundle?.projects?.length) addProject();
}

function collectDraft() {
  return { profile: collectProfile(), savedAt: new Date().toISOString() };
}

function loadDraft() {
  try {
    const raw = localStorage.getItem("qiuzhi_profile_draft");
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function saveDraft() {
  try {
    localStorage.setItem("qiuzhi_profile_draft", JSON.stringify(collectDraft()));
  } catch {
    // 忽略本地草稿保存失败。
  }
}

function updateStats() {
  $("activeJobCount").textContent = state.jobs.filter((job) => job.latest_match_score == null).length;
  $("queueCount").textContent = state.jobs.filter((job) => job.latest_match_score != null).length;
  const sessionStart = state.sessionStartedAt ? new Date(state.sessionStartedAt).getTime() : 0;
  $("historyCount").textContent = state.applications.filter((item) => {
    const createdAt = new Date(String(item.created_at || "").replace(" ", "T")).getTime();
    return item.status === "applied" && (!sessionStart || createdAt >= sessionStart);
  }).length;
}

function jobDecision(job) {
  const score = job.latest_match_score;
  if (score == null) return { key: "unmatched", label: "待分析", className: "neutral" };
  if (score >= 60) return { key: "recommended", label: "推荐投递", className: "good" };
  if (score >= 40) return { key: "watch", label: "可以看看", className: "warn" };
  return { key: "low", label: "不建议投递", className: "bad" };
}

function jobBucket(job) {
  const score = job.latest_match_score;
  if (score == null) return "unmatched";
  if (score >= 60) return "recommended";
  if (score >= 40) return "watch";
  return "low";
}

function filteredJobs() {
  return state.jobs.filter((job) => state.jobFilter === "all" || jobBucket(job) === state.jobFilter);
}

function recommendedJobs() {
  return state.jobs.filter((job) => jobBucket(job) === "recommended");
}

function selectNextRecommendedJob() {
  const jobs = recommendedJobs();
  if (!jobs.length) {
    notify("暂时没有推荐投递岗位。可以先运行快速筛选。", "error");
    return false;
  }
  const currentIndex = jobs.findIndex((job) => job.id === state.activeJobId);
  state.recommendCursor = currentIndex >= 0 ? currentIndex + 1 : state.recommendCursor + 1;
  if (state.recommendCursor >= jobs.length) state.recommendCursor = 0;
  selectJob(jobs[state.recommendCursor].id);
  state.jobFilter = "recommended";
  document.querySelectorAll(".filter-btn").forEach((item) => {
    item.classList.toggle("active", item.dataset.filter === "recommended");
  });
  renderJobs();
  notify(`已切换到推荐岗位 ${state.recommendCursor + 1}/${jobs.length}`);
  return true;
}

function renderJobs() {
  const list = $("jobsList");
  const jobs = filteredJobs();
  if (!state.jobs.length) {
    list.innerHTML = `<div class="empty">${TEXT.noPendingJobs || "暂无待处理岗位。"}</div>`;
    return;
  }
  if (!jobs.length) {
    list.innerHTML = '<div class="empty">这个分组里暂时没有岗位。</div>';
    return;
  }

  list.innerHTML = jobs
    .map((job) => {
      const active = job.id === state.activeJobId ? "active-card" : "";
      const decision = jobDecision(job);
      const score = job.latest_match_score != null ? `${Math.round(job.latest_match_score)}${TEXT.scoreUnit || " 分"}` : TEXT.notMatched || "未匹配";
      return `
        <article class="job-card ${active}" data-job-id="${job.id}">
          <div class="job-card-head">
            <h3>${esc(job.title || TEXT.unnamedJob || "未命名岗位")}</h3>
            <span class="decision-pill ${decision.className}">${decision.label}</span>
          </div>
          <p>${esc(job.company_name || TEXT.companyMissing || "公司未填写")}</p>
          <p>${esc(score)} · ${esc(job.latest_recommendation || TEXT.waitingAnalysis || "等待分析")}</p>
          <div class="actions">
            <button class="secondary" data-action="select-job" data-job-id="${job.id}">查看</button>
            <button data-action="analyze-job" data-job-id="${job.id}">分析</button>
            <button class="danger" data-action="delete-job" data-job-id="${job.id}">删除</button>
          </div>
        </article>
      `;
    })
    .join("");
}

function renderQueue() {
  const list = $("queueList");
  if (!list) return;
  const pending = state.matchQueue.filter((item) => item.status !== "archived");
  if (!pending.length) {
    list.innerHTML = `<div class="empty">${TEXT.noQueue || "暂无待匹配岗位。"}</div>`;
    return;
  }

  list.innerHTML = pending
    .map(
      (item) => `
        <article class="job-card">
          <h3>${esc(item.title || TEXT.unnamedJob || "未命名岗位")}</h3>
          <p>${esc(item.company_name || TEXT.companyMissing || "公司未填写")}</p>
          <p>${esc(item.status)} · ${item.match_score != null ? `${Math.round(item.match_score)}${TEXT.scoreUnit || " 分"}` : TEXT.notMatched || "未匹配"}</p>
          <div class="actions">
            <button class="secondary" data-action="select-job" data-job-id="${item.job_id}">查看岗位</button>
            <button class="danger" data-action="delete-job" data-job-id="${item.job_id}">删除</button>
          </div>
        </article>
      `,
    )
    .join("");
}

function renderHistory() {
  const list = $("historyList");
  if (!state.applications.length) {
    list.innerHTML = `<div class="empty">${TEXT.noHistory || "暂无投递历史。"}</div>`;
    return;
  }

  list.innerHTML = state.applications
    .map((item) => {
      const score = item.match_score != null ? `${Math.round(item.match_score)}${TEXT.scoreUnit || " 分"}` : TEXT.noScore || "无评分";
      const greeting = item.final_greeting || item.greeting_text || "";
      const url = item.url ? `<a href="${esc(item.url)}" target="_blank" rel="noreferrer">${TEXT.openJob || "打开岗位"}</a>` : "";
      return `
        <article class="history-card" data-app-id="${item.id}">
          <div class="history-head">
            <div>
              <h3>${esc(item.title || TEXT.unnamedJob || "未命名岗位")}</h3>
              <p>${esc(item.company_name || TEXT.companyMissing || "公司未填写")} · ${esc(score)} · ${esc(item.recommendation || "")}</p>
              ${url}
            </div>
            <span class="status-pill">${esc(statusText(item.status))}</span>
          </div>
          <div class="grid two compact-grid">
            <label>${TEXT.appStatus || "投递状态"}<select class="app-status">${statusOptions(item.status)}</select></label>
            <label>${TEXT.followStatus || "跟进状态"}<select class="follow-status">${followOptions(item.follow_status || "待跟进")}</select></label>
          </div>
          <label>${TEXT.nextFollow || "下次跟进时间"}<input class="next-action-at" value="${esc(item.next_action_at || "")}" placeholder="例如：2026-06-20 上午" /></label>
          <label>${TEXT.notes || "岗位备注 / 跟进记录"}<textarea class="app-notes" rows="4" placeholder="记录沟通反馈、岗位风险、下一步动作">${esc(item.notes || "")}</textarea></label>
          <label>${TEXT.finalGreeting || "最终打招呼语"}<textarea class="final-greeting" rows="3">${esc(greeting)}</textarea></label>
          <details>
            <summary>${TEXT.viewJd || "查看岗位 JD"}</summary>
            <pre>${esc(item.raw_text || TEXT.noJd || "暂无 JD")}</pre>
          </details>
          <div class="actions">
            <button data-action="save-tracking" data-app-id="${item.id}">${TEXT.saveTracking || "保存追踪"}</button>
            <button class="secondary" data-action="restore-application" data-app-id="${item.id}">${TEXT.restorePending || "恢复待处理"}</button>
          </div>
        </article>
      `;
    })
    .join("");
}

function statusText(status) {
  const map = {
    applied: TEXT.applied || "已投递",
    skipped: TEXT.skipped || "已跳过",
    not_interested: TEXT.notInterested || "不感兴趣",
    rejected: TEXT.rejected || "已拒绝",
    communicating: TEXT.communicating || "沟通中",
    interviewing: TEXT.interviewing || "面试中",
    offer: TEXT.offer || "Offer",
    restored: TEXT.restored || "已恢复",
  };
  return map[status] || status || "待跟进";
}

function statusOptions(current) {
  const items = [
    ["applied", TEXT.applied || "已投递"],
    ["communicating", TEXT.communicating || "沟通中"],
    ["interviewing", TEXT.interviewing || "面试中"],
    ["offer", TEXT.offer || "Offer"],
    ["rejected", TEXT.rejected || "已拒绝"],
    ["skipped", TEXT.skipped || "已跳过"],
    ["not_interested", TEXT.notInterested || "不感兴趣"],
    ["restored", TEXT.restored || "已恢复"],
  ];
  return items.map(([value, label]) => `<option value="${value}" ${value === current ? "selected" : ""}>${label}</option>`).join("");
}

function followOptions(current) {
  const items = [
    TEXT.pendingFollow || "待跟进",
    TEXT.communicated || "已沟通",
    TEXT.interviewScheduled || "已约面试",
    TEXT.rejected || "已拒绝",
    TEXT.paused || "暂停",
    TEXT.completed || "已完成",
  ];
  return items.map((value) => `<option value="${value}" ${value === current ? "selected" : ""}>${value}</option>`).join("");
}

function findLatestMatch(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  if (job?.latest_match_id) {
    return state.matches.find((match) => match.id === job.latest_match_id) || { id: job.latest_match_id };
  }
  return state.matches.find((match) => match.job_id === jobId);
}

function selectJob(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  if (!job) return;
  state.activeJobId = jobId;
  $("job_title").value = job.title || "";
  $("company_name").value = job.company_name || "";
  $("job_raw").value = job.raw_text || "";
  renderJobs();

  const latest = findLatestMatch(jobId);
  if (latest && latest.match_score != null) {
    renderResult(latest, job);
  } else {
    $("latestResult").innerHTML = `<div class="empty">${TEXT.loadThenAnalyze || "已载入岗位，点击“分析”开始匹配。"}</div>`;
    renderDecisionPanel(null, job);
  }
}

function renderResult(result, job = null) {
  const scores = result.scores || result.llm_raw?.scores || {};
  const strengths = result.strengths || [];
  const gaps = result.gaps || [];
  const risks = result.risks || [];
  const greeting = result.greeting_text || result.greeting || "";
  const relatedJob = job || state.jobs.find((item) => item.id === result.job_id) || {};

  $("latestResult").innerHTML = `
    <section class="result-block">
      <div class="result-head">
        <div>
          <h2>${esc(relatedJob.title || result.title || TEXT.unnamedJob || "匹配结果")}</h2>
          <p class="empty">${esc(relatedJob.company_name || result.company_name || "")}</p>
        </div>
        <span class="score">${Math.round(result.match_score || 0)} 分</span>
      </div>
      <div class="metric-row">
        ${metric("技能", scores.skill_score)}
        ${metric("项目技术栈", scores.project_score)}
        ${metric("岗位职责", scores.responsibility_score)}
        ${metric("AI 相关", scores.ai_app_relevance_score)}
      </div>
      <p><strong>${TEXT.recommendation || "建议："}</strong>${esc(result.recommendation || "")}</p>
      ${result.llm_notice ? `<div class="notice">${esc(result.llm_notice)}</div>` : ""}
      <div><strong>${TEXT.strengths || "优势"}</strong>${listItems(strengths)}</div>
      <div><strong>${TEXT.gaps || "差距"}</strong>${listItems(gaps)}</div>
      <div><strong>${TEXT.risks || "风险"}</strong>${listItems(risks)}</div>
      <div class="greeting">
        <strong>${TEXT.greeting || "打招呼语"}</strong>
        <p id="greetingText">${esc(greeting || TEXT.none || "暂无")}</p>
      </div>
      <div class="actions">
        <button data-action="apply-match" data-match-id="${result.id}">${TEXT.applyMove || "已投递，移入历史"}</button>
        <button class="secondary" data-action="skip-match" data-match-id="${result.id}">稍后看</button>
        <button class="danger" data-action="ignore-match" data-match-id="${result.id}">不感兴趣</button>
      </div>
    </section>
  `;
  renderDecisionPanel(result, relatedJob);
}

function renderDecisionPanel(result, job = {}) {
  const panel = $("decisionPanel");
  if (!panel) return;
  if (!job?.id && !result) {
    panel.innerHTML = `
      <h2>行动面板</h2>
      <p class="empty">选择一个岗位后，这里会显示建议、打招呼语和下一步动作。</p>
    `;
    return;
  }
  const score = result?.match_score ?? job.latest_match_score;
  const decision = jobDecision({ ...job, latest_match_score: score });
  const greeting = result?.greeting_text || result?.greeting || "";
  const matchId = result?.id || job.latest_match_id || "";
  panel.innerHTML = `
    <div class="decision-summary">
      <span class="decision-pill ${decision.className}">${decision.label}</span>
      <strong>${score != null ? Math.round(score) : "--"} 分</strong>
      <p>${esc(result?.recommendation || job.latest_recommendation || "先分析后再决定。")}</p>
    </div>
    <div class="action-stack">
      <button ${matchId ? "" : "disabled"} data-action="apply-match" data-match-id="${matchId}">已投递，自动下一个</button>
      <button class="secondary" ${matchId ? "" : "disabled"} data-action="copy-greeting">复制打招呼语</button>
      <button class="secondary" ${matchId ? "" : "disabled"} data-action="skip-match" data-match-id="${matchId}">稍后看</button>
      <button class="danger" ${matchId ? "" : "disabled"} data-action="ignore-match" data-match-id="${matchId}">不感兴趣</button>
    </div>
    <label>打招呼语
      <textarea id="panelGreeting" rows="8">${esc(greeting || "分析后会在这里生成可复制的打招呼语。")}</textarea>
    </label>
  `;
}

function metric(label, value) {
  return `<div class="metric"><span>${label}</span><strong>${Math.round(value || 0)}</strong></div>`;
}

function listItems(items) {
  if (!items?.length) return '<p class="empty">暂无</p>';
  return `<ul>${items.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>`;
}

async function refreshState() {
  const data = await api("/api/state");
  state.profileBundle = data.profile_bundle;
  state.jobs = data.jobs || [];
  state.matches = data.matches || [];
  state.applications = data.applications || [];
  state.crawlTasks = data.crawl_tasks || [];
  state.matchQueue = data.match_queue || [];
  state.sessionStartedAt = data.session_started_at || null;
  $("modelStatus").textContent = data.model_ready ? (TEXT.modelReady || "DeepSeek 已配置") : (TEXT.modelMissing || "未配置模型 Key");
  if (state.activeJobId && !state.jobs.some((job) => job.id === state.activeJobId)) {
    state.activeJobId = null;
    $("latestResult").innerHTML = `<div class="empty">${TEXT.movedToHistory || "当前岗位已移入历史。可以继续处理下一个岗位。"}</div>`;
    renderDecisionPanel(null, null);
  }
  fillProfile(state.profileBundle);
  const draft = loadDraft();
  if (draft?.profile && !$("name").value) {
    fillProfile({ profile: draft.profile, skills: draft.profile.skills || [], projects: draft.profile.projects || [] });
  }
  updateStats();
  renderJobs();
  renderQueue();
  renderHistory();
  if (!state.activeJobId && state.jobs.length) selectJob(state.jobs[0].id);
}

async function saveProfile() {
  const button = $("saveProfileBtn");
  setBusy(button, true, "保存中...");
  const payload = collectProfile();
  saveDraft();
  try {
    await api("/api/profile", { method: "POST", body: JSON.stringify(payload) });
    try {
      localStorage.removeItem("qiuzhi_profile_draft");
    } catch {
      // 忽略草稿清理失败。
    }
    await refreshState();
    notify(TEXT.savedProfile || "简历关键信息已保存");
  } finally {
    setBusy(button, false);
  }
}

async function analyzeJob(jobId) {
  if (!jobId) {
    notify("请先在岗位队列中选择一个岗位。", "error");
    return;
  }
  $("latestResult").innerHTML = `<div class="empty">${TEXT.analyzing || "正在分析岗位，请稍候。"}</div>`;
  const result = await api(`/api/matches/${jobId}/local`, { method: "POST" });
  await refreshState();
  state.activeJobId = jobId;
  renderResult(result.data, state.jobs.find((job) => job.id === jobId));
  notify("分析完成");
}

async function analyzeAllJobs() {
  if (!state.jobs.length) {
    notify("岗位队列为空，请先用插件读取岗位。", "error");
    return;
  }
  const button = $("runQueueBtn");
  setBusy(button, true, "分析中...");
  try {
    const jobs = [...state.jobs];
    for (let index = 0; index < jobs.length; index += 1) {
      const job = jobs[index];
      $("latestResult").innerHTML = `<div class="empty">正在分析 ${index + 1}/${jobs.length}：${esc(job.title || "未命名岗位")}</div>`;
      await api(`/api/matches/${job.id}/local`, { method: "POST" });
    }
    await refreshState();
    const next = state.jobs.find((job) => job.latest_match_score != null) || state.jobs[0];
    if (next) selectJob(next.id);
    notify(`已分析 ${jobs.length} 个岗位`);
  } finally {
    setBusy(button, false);
  }
}

async function runQueue(mode = "llm") {
  const button = mode === "local" ? $("runLocalQueueBtn") : $("runQueueBtn");
  const pendingCount = state.matchQueue.filter((item) => item.status === "pending_match").length;
  if (mode === "local" && pendingCount === 0) {
    selectNextRecommendedJob();
    return;
  }
  setBusy(button, true, mode === "local" ? "预筛中..." : "匹配中...");
  $("latestResult").innerHTML = `<div class="empty">${TEXT.queueRunning || "正在分析岗位队列。"}</div>`;
  try {
    const result = await api("/api/match-queue/run", {
      method: "POST",
      body: JSON.stringify({ limit: 20, concurrency: mode === "local" ? 6 : 3, mode }),
    });
    await refreshState();
    const count = result.data?.matched?.length || 0;
    if (count > 0) {
      $("latestResult").innerHTML = `<div class="empty">${TEXT.queueDonePrefix || "队列运行完成，本次分析 "}${count}${TEXT.queueDoneSuffix || " 个岗位。"}</div>`;
      notify(`队列完成，已分析 ${count} 个岗位`);
      selectNextRecommendedJob();
    } else if (mode === "local") {
      $("latestResult").innerHTML = '<div class="empty">没有新的待筛选岗位，已为你切换推荐岗位。</div>';
      selectNextRecommendedJob();
    } else {
      $("latestResult").innerHTML = '<div class="empty">没有新的待匹配岗位。</div>';
      notify("没有新的待匹配岗位");
    }
  } finally {
    setBusy(button, false);
  }
}

async function markApplication(matchId, status) {
  const match = state.matches.find((item) => item.id === Number(matchId)) || {};
  await api(`/api/applications/${matchId}`, {
    method: "POST",
    body: JSON.stringify({
      status,
      final_greeting: match.greeting_text || match.greeting || "",
      notes: "",
      reason: status,
    }),
  });
  await refreshState();
  notify(status === "applied" ? "已移入投递历史" : "已处理该岗位");
  switchTopTab("workspacePage");
  const next = state.jobs[0];
  if (next) selectJob(next.id);
  else renderDecisionPanel(null, null);
}

async function deleteJob(jobId) {
  if (!confirm("确定删除这个岗位吗？删除后不会进入投递历史。")) return;
  await api(`/api/jobs/${jobId}`, { method: "DELETE" });
  if (state.activeJobId === Number(jobId)) {
    state.activeJobId = null;
    $("latestResult").innerHTML = '<div class="empty">岗位已删除。请选择下一个岗位。</div>';
  }
  await refreshState();
  notify("岗位已删除");
}

async function clearJobs() {
  if (!confirm("确定清空岗位队列里的所有岗位吗？投递历史和简历资料会保留。")) return;
  const result = await api("/api/session/clear", { method: "POST" });
  state.activeJobId = null;
  $("job_title").value = "";
  $("company_name").value = "";
  $("job_raw").value = "";
  $("latestResult").innerHTML = `<div class="empty">${esc(result.message || "已清空岗位队列。")}</div>`;
  await refreshState();
  notify("已清空所有岗位");
}

function continueAddJob() {
  switchTopTab("workspacePage");
  const requestId = `continue-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const button = $("continueAddBtn");
  setBusy(button, true, "继续抓取中...");
  $("latestResult").innerHTML = '<div class="empty">正在请求扩展继续从上一次 BOSS 页面抓取岗位...</div>';

  const timeout = window.setTimeout(() => {
    window.removeEventListener("message", handleContinueResponse);
    setBusy(button, false);
    notify("没有收到扩展响应，请确认扩展已重新加载，并先在 BOSS 页面抓取过一次。", "error");
  }, 12000);

  function handleContinueResponse(event) {
    if (event.source !== window || event.data?.source !== "qiuzhi-extension") return;
    if (event.data.type !== "CONTINUE_LAST_IMPORT_RESULT" || event.data.requestId !== requestId) return;
    window.clearTimeout(timeout);
    window.removeEventListener("message", handleContinueResponse);
    setBusy(button, false);
    const response = event.data.response || {};
    if (response.ok) {
      notify("已继续抓取岗位，正在刷新列表");
      refreshState();
    } else {
      $("latestResult").innerHTML = `<div class="notice">${esc(response.error || "继续抓取失败")}</div>`;
      notify(response.error || "继续抓取失败", "error");
    }
  }

  window.addEventListener("message", handleContinueResponse);
  window.postMessage(
    {
      source: "qiuzhi-local-app",
      type: "CONTINUE_LAST_IMPORT",
      requestId,
      payload: { limit: 10 },
    },
    "*",
  );
}

async function saveTracking(applicationId) {
  const card = document.querySelector(`[data-app-id="${applicationId}"]`);
  if (!card) return;
  await api(`/api/applications/${applicationId}`, {
    method: "PATCH",
    body: JSON.stringify({
      status: card.querySelector(".app-status").value,
      follow_status: card.querySelector(".follow-status").value,
      next_action_at: card.querySelector(".next-action-at").value,
      notes: card.querySelector(".app-notes").value,
      final_greeting: card.querySelector(".final-greeting").value,
    }),
  });
  await refreshState();
  switchTopTab("historyPage");
  notify("追踪信息已保存");
}

async function restoreApplication(applicationId) {
  await api(`/api/applications/${applicationId}/restore`, { method: "POST" });
  await refreshState();
  switchTopTab("workspacePage");
  notify("岗位已恢复到待处理");
}

function openExtensionHint() {
  $("latestResult").innerHTML = `<div class="notice">${TEXT.extensionHint || "请打开 BOSS 直聘搜索结果页或岗位详情页，再点击浏览器扩展中的“采集当前页面可见岗位”。"}</div>`;
  notify("已显示插件使用提示");
}

function bindEvents() {
  document.querySelectorAll(".tab-btn").forEach((button) => {
    button.addEventListener("click", () => switchTopTab(button.dataset.tab));
  });
  document.querySelectorAll(".filter-btn").forEach((button) => {
    button.addEventListener("click", () => {
      state.jobFilter = button.dataset.filter;
      document.querySelectorAll(".filter-btn").forEach((item) => item.classList.toggle("active", item === button));
      renderJobs();
    });
  });

  $("saveProfileBtn").addEventListener("click", saveProfile);
  document.querySelectorAll("input, textarea").forEach((node) => node.addEventListener("input", saveDraft));
  $("addProjectBtn").addEventListener("click", () => addProject());
  $("runQueueBtn").addEventListener("click", analyzeAllJobs);
  $("runLocalQueueBtn").addEventListener("click", () => runQueue("local"));
  $("clearJobsBtn").addEventListener("click", clearJobs);
  $("continueAddBtn").addEventListener("click", continueAddJob);
  $("readLatestJobBtn").addEventListener("click", openExtensionHint);
  $("resetProfileBtn").addEventListener("click", async () => {
    if (!confirm(TEXT.confirmClearProfile || "确定清空当前简历信息并重新录入吗？")) return;
    await api("/api/profile", { method: "DELETE" });
    try {
      localStorage.removeItem("qiuzhi_profile_draft");
    } catch {}
    await refreshState();
    notify(TEXT.clearedProfile || "简历信息已清空，请重新录入后保存。");
  });

  document.body.addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    const action = button.dataset.action;
    if (action === "select-job") await selectJob(Number(button.dataset.jobId));
    else if (action === "analyze-job") await analyzeJob(Number(button.dataset.jobId));
    else if (action === "apply-match") await markApplication(button.dataset.matchId, "applied");
    else if (action === "skip-match") await markApplication(button.dataset.matchId, "skipped");
    else if (action === "ignore-match") await markApplication(button.dataset.matchId, "not_interested");
    else if (action === "copy-greeting") {
      const text = $("panelGreeting")?.value || $("greetingText")?.textContent || "";
      await navigator.clipboard.writeText(text);
      notify("打招呼语已复制");
    } else if (action === "delete-job") await deleteJob(button.dataset.jobId);
    else if (action === "save-tracking") await saveTracking(button.dataset.appId);
    else if (action === "restore-application") await restoreApplication(button.dataset.appId);
  });
}

bindEvents();
refreshState().catch((error) => {
  console.error(error);
  notify(error.message, "error");
});
