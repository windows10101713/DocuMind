const STORAGE_KEY = "lps-azure-main-v1";
const USER_STORAGE_KEY = "lps-current-user";
const ENDPOINT = "/api/llm/chat";
const RESEARCH_ENDPOINT = "/api/research";
const USERS_ENDPOINT = "/api/users";
const STATE_ENDPOINT = "/api/state";
const SETTINGS_ENDPOINT = "/api/settings";
const THEME_STORAGE_KEY = "lps-theme";
const FONT_SIZE_KEY = "lps-font-size";
const DENSITY_KEY = "lps-density";
const PIN_STORAGE_PREFIX = "lps-pin-";
const AUTH_TOKEN_KEY = "lps-auth-token";
const AUTH_USER_KEY = "lps-auth-user";
const AUTH_ENDPOINT = "/api/auth";
const MODEL = "gpt-4.1-mini-gs";
const PROXY_REQUEST_TIMEOUT_MS = 25000;
const RESEARCH_REQUEST_TIMEOUT_MS = 9000;
const TOTAL_RESPONSE_TIMEOUT_MS = 45000;
const SERVER_SYNC_DEBOUNCE_MS = 1200;
let azureConfigured = false;
let editingIndex = -1;
let editingDraft = "";
let editingMessageIndex = -1;
let editingMessageDraft = "";
let isSending = false;
let cooldownUntil = 0;
let currentUser = localStorage.getItem(USER_STORAGE_KEY) || "guest";
let authToken = sessionStorage.getItem(AUTH_TOKEN_KEY) || "";
let authUser = sessionStorage.getItem(AUTH_USER_KEY) || "";
let userSettings = { model: MODEL, temperature: 0.3, maxTokens: 700 };
let serverSyncTimer = null;

const state = loadState();
const el = {
  chat: document.getElementById("chat"),
  input: document.getElementById("input"),
  send: document.getElementById("send"),
  aiStatus: document.getElementById("ai-status"),
  usageStatus: document.getElementById("usage-status"),
  dbStatus: document.getElementById("db-status"),
  countMsg: document.getElementById("count-msg"),
  countItem: document.getElementById("count-item"),
  items: document.getElementById("items"),
  userName: document.getElementById("user-name"),
  userSwitch: document.getElementById("user-switch"),
  settingsToggle: document.getElementById("settings-toggle"),
  settingsPanel: document.getElementById("settings-panel"),
  settingsModel: document.getElementById("settings-model"),
  settingsTemperature: document.getElementById("settings-temperature"),
  settingsMaxTokens: document.getElementById("settings-max-tokens"),
  settingsSave: document.getElementById("settings-save"),
  settingsStatus: document.getElementById("settings-status"),
  settingsFontSize: document.getElementById("settings-font-size"),
  settingsDensity: document.getElementById("settings-density"),
  settingsOldPin: document.getElementById("settings-old-pin"),
  settingsNewPin: document.getElementById("settings-new-pin"),
  pinSave: document.getElementById("pin-save"),
  pinStatus: document.getElementById("pin-status"),
  themeToggle: document.getElementById("theme-toggle"),
  authStatus: document.getElementById("auth-status"),
  authUsername: document.getElementById("auth-username"),
  authPassword: document.getElementById("auth-password"),
  authLogin: document.getElementById("auth-login"),
  authRegister: document.getElementById("auth-register"),
  authLogout: document.getElementById("auth-logout"),
};

init();

async function init() {
  resetUsageIfNewDay();
  recoverDanglingLoadingMessages();
  if (!state.messages.length) {
    pushMessage("ai", "안녕하세요. 저는 Azure OpenAI 기반 생활 계획 AI입니다.\n일정, 메모, 루틴을 바로 입력해 주세요.");
  }
  if (el.userName) el.userName.value = currentUser;
  refreshThemeToggleLabel();
  applyFontSize(localStorage.getItem(FONT_SIZE_KEY) || "medium");
  applyDensity(localStorage.getItem(DENSITY_KEY) || "comfortable");
  refreshAuthUi();
  render();
  await checkAzureHealth();
  if (authUser && authToken) {
    currentUser = authUser;
    if (el.userName) el.userName.value = currentUser;
  }
  await loadUserFromServer(currentUser, { silent: true });
  bindEvents();
  setInterval(checkAzureHealth, 60000);
}

function recoverDanglingLoadingMessages() {
  let changed = false;
  state.messages = state.messages.map((m) => {
    if (m?.role === "ai" && m?.text === "생각 중...") {
      changed = true;
      return {
        ...m,
        text: "이전 요청이 지연되어 자동 종료되었습니다. 같은 요청을 다시 보내면 이어서 처리합니다.",
      };
    }
    return m;
  });

  if (changed) {
    persist();
  }
}

function bindEvents() {
  el.send.addEventListener("click", send);
  el.input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  });
  el.items.addEventListener("click", handleItemActions);
  el.chat.addEventListener("click", handleChatActions);

  const exportBtn = document.getElementById("export-json");
  if (exportBtn) {
    exportBtn.addEventListener("click", exportDataAsJson);
  }

  if (el.userSwitch) {
    el.userSwitch.addEventListener("click", () => {
      const name = (el.userName?.value || "").trim();
      if (!name) return;
      loadUserFromServer(name);
    });
  }

  if (el.settingsToggle) {
    el.settingsToggle.addEventListener("click", () => {
      el.settingsPanel?.classList.toggle("is-hidden");
    });
  }

  if (el.settingsSave) {
    el.settingsSave.addEventListener("click", saveUserSettings);
  }

  if (el.settingsFontSize) {
    el.settingsFontSize.addEventListener("change", () => applyFontSize(el.settingsFontSize.value));
  }

  if (el.settingsDensity) {
    el.settingsDensity.addEventListener("change", () => applyDensity(el.settingsDensity.value));
  }

  if (el.pinSave) {
    el.pinSave.addEventListener("click", saveUserPin);
  }

  if (el.themeToggle) {
    el.themeToggle.addEventListener("click", toggleTheme);
  }

  if (el.authLogin) {
    el.authLogin.addEventListener("click", loginAccount);
  }

  if (el.authRegister) {
    el.authRegister.addEventListener("click", registerAccount);
  }

  if (el.authLogout) {
    el.authLogout.addEventListener("click", logoutAccount);
  }
}

function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  localStorage.setItem(THEME_STORAGE_KEY, next);
  refreshThemeToggleLabel();
}

function toggleTheme() {
  const current = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  applyTheme(current === "dark" ? "light" : "dark");
}

function refreshThemeToggleLabel() {
  if (!el.themeToggle) return;
  const isDark = document.documentElement.dataset.theme === "dark";
  el.themeToggle.textContent = isDark ? "☀️ 화이트모드" : "🌙 다크모드";
}

async function checkAzureHealth() {
  try {
    const res = await fetch("/health");
    const data = await res.json();
    azureConfigured = Boolean(data?.providers?.azure?.configured);
    refreshAiStatus();
  } catch (_error) {
    azureConfigured = false;
    refreshAiStatus();
  }
}

async function send() {
  if (isSending) return;
  const text = el.input.value.trim();
  if (!text) return;

  pushMessage("user", text);
  el.input.value = "";
  render();

  await requestAiReply(text);
}

async function requestAiReply(text) {
  if (isSending) return;
  isSending = true;
  el.send.disabled = true;

  const loadingId = `loading-${Date.now()}`;
  state.messages.push({ id: loadingId, role: "ai", text: "생각 중...", createdAt: new Date().toISOString() });
  render();

  try {
    await waitIfCoolingDown();

    const aiText = await withTimeout(
      runAssistantFlow(text),
      TOTAL_RESPONSE_TIMEOUT_MS + 5000,
      "응답 대기 시간이 길어 자동 종료했습니다."
    );
    replaceLoading(loadingId, aiText);
    refreshAiStatus();
    extractItem(text);
  } catch (error) {
    const reason = error instanceof Error ? error.message : "알 수 없는 오류";
    const diagnostics = parseAzureError(reason);
    if (diagnostics.type === "rate_limit") {
      replaceLoading(loadingId, diagnostics.message + "\n\n" + fallback(text));
    } else if (diagnostics.type === "transient") {
      replaceLoading(loadingId, diagnostics.message + "\n\n" + fallback(text));
    } else {
      replaceLoading(loadingId, buildAzureHelpMessage(reason) + "\n\n" + fallback(text));
    }
    refreshAiStatus();
    extractItem(text);
  } finally {
    state.usage += 1;
    persist();
    render();
    el.send.disabled = false;
    isSending = false;
  }
}


async function runAssistantFlow(text) {
  const research = await fetchResearchContext(text);

  if (!azureConfigured) {
    return fallback(text);
  }

  return askAzure(text, { research });
}

async function askAzure(userText, options = {}) {
  const research = options?.research || null;
  const maxAttempts = 2;
  const deadline = Date.now() + TOTAL_RESPONSE_TIMEOUT_MS;

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    if (Date.now() > deadline) {
      throw new Error("요청 시간 초과: 응답이 지연되어 안전 종료했습니다.");
    }

    const useCompact = attempt >= 2;
    const payload = buildAzurePayload(userText, useCompact, research);
    const remainingMs = Math.max(4000, deadline - Date.now());
    const result = await requestProxy(payload, Math.min(PROXY_REQUEST_TIMEOUT_MS, remainingMs));

    if (result.ok) {
      return String(result.content || "응답이 비어 있습니다.");
    }

    const diagnostics = parseAzureError(result.error);
    const canRetryRateLimit = diagnostics.type === "rate_limit" && attempt < maxAttempts;
    const canRetryServerError = result.status >= 500 && attempt < maxAttempts;

    if (canRetryRateLimit || canRetryServerError) {
      // 서버가 이미 실제 대기시간(retryAfterMs)을 알려주므로 여기서 딱 한 번만 그만큼 기다린다.
      const waitMs = computeClientBackoffMs(attempt, result.retryAfterMs);
      setCooldown(waitMs);
      const sec = Math.max(1, Math.ceil(waitMs / 1000));
      el.aiStatus.textContent = `Azure 요청 한도 초과: ${sec}초 후 자동 재시도합니다.`;
      await delay(waitMs);
      continue;
    }

    throw new Error(result.error || "요청 재시도에 실패했습니다.");
  }

  throw new Error("요청 재시도에 실패했습니다.");
}

function buildAzurePayload(userText, compact = false, research = null) {
  const contextLimit = compact ? 4 : 8;
  const baseMaxTokens = Number.isFinite(userSettings.maxTokens) ? userSettings.maxTokens : 700;
  const maxTokens = compact ? Math.min(420, baseMaxTokens) : baseMaxTokens;

  const recent = state.messages
    .filter((m) => m.text !== "생각 중...")
    .slice(-contextLimit)
    .map((m) => ({
      role: m.role === "ai" ? "assistant" : "user",
      content: m.text,
    }));

  return {
    provider: "azure",
    model: userSettings.model || MODEL,
    messages: [
      {
        role: "system",
        content: buildSystemPrompt(),
      },
      ...(research ? [{ role: "system", content: buildResearchPrompt(research) }] : []),
      ...recent,
      { role: "user", content: userText },
    ],
    temperature: compact ? 0.2 : (Number.isFinite(userSettings.temperature) ? userSettings.temperature : 0.3),
    max_tokens: maxTokens,
  };
}

function buildSystemPrompt() {
  return [
    "당신은 한국어 실전 도우미다.",
    "질문 의도를 스스로 판단해서 답변 형식을 결정한다.",
    "체크리스트를 강제하지 말고, 질문에 맞는 자연스러운 설명/계획/비교/요약을 선택한다.",
    "인터넷 참고자료가 주어지면 우선 반영하되, 관련성이 낮은 자료는 걸러서 사용한다.",
    "확실하지 않은 정보는 추정이라고 명시하고, 필요한 경우 추가 확인 방법을 짧게 제시한다.",
    "응답은 Markdown으로 작성한다.",
  ].join("\n");
}

function buildResearchPrompt(research) {
  const sources = Array.isArray(research?.sources) ? research.sources.slice(0, 8) : [];
  const lines = [
    "다음은 인터넷 조사 결과다. 이 자료를 근거로 답하되, 질문과 관련성이 낮은 항목은 제외하라:",
    `- query: ${String(research?.query || "")}`,
    `- fetchedAt: ${String(research?.fetchedAt || "")}`,
    `- sourceCount: ${sources.length}`,
    "- sources:",
  ];

  for (const item of sources) {
    const source = String(item?.source || "source");
    const title = String(item?.title || "자료").slice(0, 120);
    const snippet = String(item?.snippet || "").replace(/\s+/g, " ").slice(0, 220);
    const url = String(item?.url || "");
    lines.push(`  - { source: "${escapeForPrompt(source)}", title: "${escapeForPrompt(title)}", snippet: "${escapeForPrompt(snippet)}", url: "${escapeForPrompt(url)}" }`);
  }

  lines.push("답변 시 핵심 근거 1~3개만 간결하게 인용하라.");
  return lines.join("\n");
}

function escapeForPrompt(value) {
  return String(value || "")
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"');
}

async function fetchResearchContext(text) {
  let timer = null;
  try {
    const controller = new AbortController();
    timer = setTimeout(() => controller.abort(), RESEARCH_REQUEST_TIMEOUT_MS);
    const url = `${RESEARCH_ENDPOINT}?q=${encodeURIComponent(text)}`;
    const res = await fetch(url, { signal: controller.signal });
    if (!res.ok) return null;
    const data = await res.json();
    if (!Array.isArray(data?.sources) || !data.sources.length) return null;
    return data;
  } catch (_error) {
    return null;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function requestProxy(payload, timeoutMs = PROXY_REQUEST_TIMEOUT_MS) {
  let timer = null;
  try {
    const controller = new AbortController();
    timer = setTimeout(() => controller.abort(), timeoutMs);
    const res = await fetch(ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    const raw = await res.text();
    let data = null;
    try {
      data = raw ? JSON.parse(raw) : null;
    } catch (_error) {
      data = null;
    }

    if (res.ok) {
      return {
        ok: true,
        content: data?.content || "",
        status: res.status,
        retryAfterMs: 0,
        error: "",
      };
    }

    const errorMessage = data?.error || raw || `request failed (${res.status})`;
    const retryAfterMs = Number.isFinite(data?.retryAfterMs) ? data.retryAfterMs : 0;

    return {
      ok: false,
      content: "",
      status: res.status,
      retryAfterMs,
      error: errorMessage,
    };
  } catch (error) {
    return {
      ok: false,
      content: "",
      status: 0,
      retryAfterMs: 0,
      error: error instanceof DOMException && error.name === "AbortError" ? "요청 시간 초과" : error instanceof Error ? error.message : "network error",
    };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

function parseAzureError(reason) {
  const lower = String(reason || "").toLowerCase();
  if (lower.includes("rate limit") || lower.includes("429") || lower.includes("too many requests")) {
    return {
      type: "rate_limit",
      message: [
        "Azure 요청 한도(rate limit) 초과로 응답이 늦어지고 있습니다.",
        "- 배포된 모델의 분당 요청/토큰 한도가 낮게 설정되어 있습니다.",
        "- 실제 대기시간만큼 1회 자동 재시도했습니다.",
        "- 계속 반복되면 Azure 배포 쿼터(TPM/RPM) 상향이 필요합니다.",
      ].join("\n"),
    };
  }

  if (lower.includes("시간 초과") || lower.includes("timeout") || lower.includes("failed to fetch") || lower.includes("network")) {
    return {
      type: "transient",
      message: [
        "일시적인 네트워크 지연으로 응답이 늦어졌습니다.",
        "- 자동으로 안전 종료했고 화면은 정상 상태입니다.",
        "- 같은 요청을 다시 보내면 대부분 정상 처리됩니다.",
      ].join("\n"),
    };
  }

  if (lower.includes("endpoint") || lower.includes("key") || lower.includes("not configured")) {
    return { type: "config", message: "Azure 설정 확인 필요" };
  }

  return { type: "unknown", message: "일시 오류" };
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function withTimeout(promise, timeoutMs, message) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      reject(new Error(message));
    }, timeoutMs);

    promise
      .then((value) => resolve(value))
      .catch((error) => reject(error))
      .finally(() => clearTimeout(timer));
  });
}

function computeClientBackoffMs(attempt, retryAfterMs) {
  if (Number.isFinite(retryAfterMs) && retryAfterMs > 0) {
    return Math.min(retryAfterMs, 30000);
  }
  const base = 1800;
  const jitter = Math.floor(Math.random() * 450);
  return Math.min(base * 2 ** (attempt - 1) + jitter, 14000);
}

function setCooldown(ms) {
  cooldownUntil = Math.max(cooldownUntil, Date.now() + ms);
}

async function waitIfCoolingDown() {
  const now = Date.now();
  if (cooldownUntil <= now) return;
  const waitMs = cooldownUntil - now;
  const sec = Math.max(1, Math.ceil(waitMs / 1000));
  el.aiStatus.textContent = `요청 혼잡으로 ${sec}초 대기 중...`;
  await delay(waitMs);
}

function refreshAiStatus() {
  if (azureConfigured) {
    el.aiStatus.textContent = "Azure OpenAI + 인터넷 조사 활성";
  } else {
    el.aiStatus.textContent = "Azure 키/엔드포인트 미설정 또는 프록시 연결 실패";
  }
}

function buildAzureHelpMessage(reason) {
  const header = `Azure 응답 실패: ${reason}`;
  const guide = [
    "해결 순서:",
    "1) .env 파일 생성 (프로젝트 루트)",
    "2) 아래 2개 값 입력",
    "   AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/",
    "   AZURE_OPENAI_KEY=<your-key>",
    "3) 프록시 재시작: npm run start:proxy",
    "4) 페이지 새로고침",
  ].join("\n");
  return `${header}\n\n${guide}`;
}

function fallback(text) {
  return [
    "현재 AI 응답이 지연되어 임시 안내만 제공합니다.",
    "- 잠시 후 같은 질문을 다시 보내면 인터넷 조사 데이터를 포함해 자동으로 재시도됩니다.",
    "- 계속 지연되면 질문에 지역/시간/조건을 더 구체적으로 적어주세요.",
  ].join("\n");
}

function extractItem(text) {
  const q = text.toLowerCase();
  const parsedDateTime = parseDateTimeInfo(text);
  const hasKeyword =
    q.includes("회의") ||
    q.includes("약속") ||
    q.includes("시") ||
    q.includes("메모") ||
    q.includes("운동") ||
    q.includes("약") ||
    q.includes("공부") ||
    q.includes("일정") ||
    q.includes("예약");

  if (!hasKeyword && !parsedDateTime.hasDateTime) return;

  state.items.unshift({
    text,
    at: new Date().toISOString(),
    scheduleLabel: parsedDateTime.label,
    scheduleIso: parsedDateTime.iso,
  });
  state.items = state.items.slice(0, 8);
}

function parseDateTimeInfo(text) {
  const raw = String(text || "");
  const lower = raw.toLowerCase();

  let dayOffset = null;
  let dayLabel = "";
  if (lower.includes("오늘")) {
    dayOffset = 0;
    dayLabel = "오늘";
  } else if (lower.includes("내일")) {
    dayOffset = 1;
    dayLabel = "내일";
  } else if (lower.includes("모레")) {
    dayOffset = 2;
    dayLabel = "모레";
  } else if (lower.includes("글피")) {
    dayOffset = 3;
    dayLabel = "글피";
  }

  const timeMatch = raw.match(/(오전|오후)?\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분?)?/);
  const colonMatch = raw.match(/\b(\d{1,2}):(\d{2})\b/);

  let hasTime = false;
  let hour = 0;
  let minute = 0;
  let period = "";

  if (timeMatch) {
    period = timeMatch[1] || "";
    hour = Number(timeMatch[2]);
    minute = Number(timeMatch[3] || 0);
    if (Number.isFinite(hour) && hour >= 0 && hour <= 23 && Number.isFinite(minute) && minute >= 0 && minute <= 59) {
      if (period === "오후" && hour < 12) hour += 12;
      if (period === "오전" && hour === 12) hour = 0;
      hasTime = true;
    }
  } else if (colonMatch) {
    hour = Number(colonMatch[1]);
    minute = Number(colonMatch[2]);
    if (Number.isFinite(hour) && hour >= 0 && hour <= 23 && Number.isFinite(minute) && minute >= 0 && minute <= 59) {
      hasTime = true;
    }
  }

  const hasDateTime = dayOffset !== null || hasTime;
  if (!hasDateTime) {
    return { hasDateTime: false, label: "", iso: "" };
  }

  const now = new Date();
  const target = new Date(now);
  if (dayOffset !== null) {
    target.setDate(now.getDate() + dayOffset);
  }
  if (hasTime) {
    target.setHours(hour, minute, 0, 0);
  }

  const datePart = `${target.getFullYear()}-${String(target.getMonth() + 1).padStart(2, "0")}-${String(target.getDate()).padStart(2, "0")}`;
  const timePart = hasTime ? `${String(target.getHours()).padStart(2, "0")}:${String(target.getMinutes()).padStart(2, "0")}` : "시간 미지정";
  const label = `${dayLabel || datePart} ${timePart}`.trim();
  const iso = hasTime ? `${datePart}T${timePart}:00` : `${datePart}T00:00:00`;
  return { hasDateTime: true, label, iso };
}

function pushMessage(role, text) {
  state.messages.push({ id: `${Date.now()}-${Math.random()}`, role, text, createdAt: new Date().toISOString() });
  state.messages = state.messages.slice(-60);
  persist();
}

function replaceLoading(id, text) {
  const idx = state.messages.findIndex((m) => m.id === id);
  if (idx >= 0) state.messages[idx].text = text;
}

function render() {
  el.chat.innerHTML = "";
  state.messages.forEach((m, index) => {
    const node = document.createElement("div");
    const isLoading = m.role === "ai" && m.text === "생각 중...";
    const isEditing = m.role === "user" && index === editingMessageIndex;
    node.className = `msg ${m.role}${isLoading ? " is-loading" : ""}${isEditing ? " is-editing" : ""}`;
    node.dataset.id = m.id;
    const timeLabel = m.createdAt ? formatRelativeTime(m.createdAt) : "";

    let actionsHtml = "";
    if (m.role === "ai" && !isLoading) {
      actionsHtml = `
        <button type="button" class="msg-copy" data-action="copy-msg" data-index="${index}" aria-label="답변 복사">복사</button>
        <button type="button" class="msg-copy" data-action="regenerate-msg" data-index="${index}" aria-label="답변 재생성">재생성</button>
      `;
    } else if (m.role === "user" && !isEditing) {
      actionsHtml = `<button type="button" class="msg-copy" data-action="edit-msg" data-index="${index}" aria-label="메시지 수정">수정</button>`;
    }

    const bodyHtml = isEditing
      ? `
        <textarea class="msg-edit-input">${escapeHtml(editingMessageDraft)}</textarea>
        <div class="msg-edit-actions">
          <button type="button" class="item-btn" data-action="save-msg" data-index="${index}">저장 후 재생성</button>
          <button type="button" class="item-btn" data-action="cancel-msg" data-index="${index}">취소</button>
        </div>
      `
      : `<div class="msg-body">${isLoading ? renderThinkingIndicator() : formatMessageBody(m.role, m.text)}</div>`;

    node.innerHTML = `
      <div class="msg-head">
        <span class="role">${m.role === "ai" ? "AI" : "사용자"}</span>
        ${timeLabel ? `<span class="msg-time">${timeLabel}</span>` : ""}
        ${actionsHtml}
      </div>
      ${bodyHtml}
    `;
    el.chat.appendChild(node);
  });
  el.chat.scrollTop = el.chat.scrollHeight;

  el.countMsg.textContent = String(state.messages.length);
  el.countItem.textContent = String(state.items.length);
  el.usageStatus.textContent = `오늘 대화 ${state.usage}회`;

  el.items.innerHTML = state.items.length
    ? state.items
        .map((i, index) => {
          if (index === editingIndex) {
            return `
              <div class="list-item">
                <textarea class="item-edit-input" data-index="${index}">${escapeHtml(editingDraft)}</textarea>
                <div class="item-actions">
                  <button type="button" class="item-btn" data-action="save" data-index="${index}">저장</button>
                  <button type="button" class="item-btn" data-action="cancel" data-index="${index}">취소</button>
                </div>
              </div>
            `;
          }

          return `
            <div class="list-item">
              <div class="list-item-text">${escapeHtml(i.text)}</div>
              ${i.scheduleLabel ? `<div class="list-item-meta">예상 일정: ${escapeHtml(i.scheduleLabel)}</div>` : ""}
              <div class="item-actions">
                <button type="button" class="item-btn" data-action="edit" data-index="${index}">수정</button>
                <button type="button" class="item-btn danger" data-action="delete" data-index="${index}">삭제</button>
              </div>
            </div>
          `;
        })
        .join("")
    : '<div class="small">아직 추출된 항목이 없습니다.</div>';
}

function formatMessageBody(role, text) {
  if (role !== "ai") {
    return escapeHtml(text).replace(/\n/g, "<br>");
  }

  const safe = escapeHtml(text);
  let html = safe.replace(/\n/g, "<br>");
  if (window.marked && typeof window.marked.parse === "function") {
    html = window.marked.parse(safe, { breaks: true, gfm: true });
  }

  // AI/인터넷 조사 결과에 악성 링크나 태그가 섞여올 수 있어 렌더링 전 살균한다.
  if (window.DOMPurify && typeof window.DOMPurify.sanitize === "function") {
    return window.DOMPurify.sanitize(html, { ALLOWED_URI_REGEXP: /^(?:https?|mailto):/i });
  }

  return html;
}

function renderThinkingIndicator() {
  return '<span class="thinking-dots"><span></span><span></span><span></span></span>';
}

function handleChatActions(event) {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;

  const action = target.dataset.action;
  const index = Number(target.dataset.index);
  if (!action) return;

  if (action === "copy-msg") {
    copyMessageText(index);
    return;
  }

  if (action === "regenerate-msg") {
    regenerateMessage(index);
    return;
  }

  if (action === "edit-msg") {
    editingMessageIndex = index;
    editingMessageDraft = state.messages[index]?.text || "";
    render();
    return;
  }

  if (action === "cancel-msg") {
    editingMessageIndex = -1;
    editingMessageDraft = "";
    render();
    return;
  }

  if (action === "save-msg") {
    if (isSending) return;
    const input = el.chat.querySelector(".msg.is-editing .msg-edit-input");
    const nextText = input instanceof HTMLTextAreaElement ? input.value.trim() : "";
    if (!nextText) return;

    state.messages[index].text = nextText;
    state.messages[index].editedAt = new Date().toISOString();
    // 수정한 메시지 이후의 대화는 새 맥락과 맞지 않으므로 제거하고 재생성한다.
    state.messages = state.messages.slice(0, index + 1);
    editingMessageIndex = -1;
    editingMessageDraft = "";
    persist();
    render();
    requestAiReply(nextText);
  }
}

async function regenerateMessage(aiIndex) {
  if (isSending) return;
  let userIndex = aiIndex - 1;
  while (userIndex >= 0 && state.messages[userIndex]?.role !== "user") {
    userIndex -= 1;
  }
  if (userIndex < 0) return;

  const userText = state.messages[userIndex].text;
  state.messages = state.messages.slice(0, userIndex + 1);
  persist();
  render();
  await requestAiReply(userText);
}

async function copyMessageText(index) {
  const message = state.messages[index];
  if (!message) return;

  try {
    await navigator.clipboard.writeText(message.text);
    flashCopyFeedback(index, "복사됨");
  } catch (_error) {
    flashCopyFeedback(index, "복사 실패");
  }
}

function flashCopyFeedback(index, label) {
  const btn = el.chat.querySelector(`[data-action="copy-msg"][data-index="${index}"]`);
  if (!btn) return;
  const original = btn.textContent;
  btn.textContent = label;
  setTimeout(() => {
    btn.textContent = original;
  }, 1200);
}

function handleItemActions(event) {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;

  const action = target.dataset.action;
  const index = Number(target.dataset.index);
  if (!Number.isInteger(index) || index < 0 || index >= state.items.length) return;

  if (action === "edit") {
    editingIndex = index;
    editingDraft = state.items[index]?.text || "";
    render();
    return;
  }

  if (action === "cancel") {
    editingIndex = -1;
    editingDraft = "";
    render();
    return;
  }

  if (action === "save") {
    const input = el.items.querySelector(`.item-edit-input[data-index="${index}"]`);
    const nextText = input instanceof HTMLTextAreaElement ? input.value.trim() : "";
    if (!nextText) return;
    const parsedDateTime = parseDateTimeInfo(nextText);
    state.items[index].text = nextText;
    state.items[index].editedAt = new Date().toISOString();
    state.items[index].scheduleLabel = parsedDateTime.label;
    state.items[index].scheduleIso = parsedDateTime.iso;
    editingIndex = -1;
    editingDraft = "";
    persist();
    render();
    return;
  }

  if (action === "delete") {
    state.items.splice(index, 1);
    if (editingIndex === index) {
      editingIndex = -1;
      editingDraft = "";
    }
    persist();
    render();
  }
}

function clearAll() {
  state.messages = [];
  state.usage = 0;
  state.usageDate = todayKey();
  editingIndex = -1;
  editingDraft = "";
  pushMessage("ai", "채팅 초기화 완료. 메모는 유지됩니다. 새 계획을 입력해 주세요.");
  persist();
  render();
}

function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { messages: [], items: [], usage: 0, usageDate: todayKey() };
    const parsed = JSON.parse(raw);
    return {
      messages: Array.isArray(parsed.messages) ? parsed.messages : [],
      items: Array.isArray(parsed.items) ? parsed.items : [],
      usage: Number.isFinite(parsed.usage) ? parsed.usage : 0,
      usageDate: typeof parsed.usageDate === "string" ? parsed.usageDate : todayKey(),
    };
  } catch (_error) {
    return { messages: [], items: [], usage: 0, usageDate: todayKey() };
  }
}

function resetUsageIfNewDay() {
  const today = todayKey();
  if (state.usageDate !== today) {
    state.usageDate = today;
    state.usage = 0;
    persist();
  }
}

function persist() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  scheduleServerSync();
}

function scheduleServerSync() {
  if (serverSyncTimer) clearTimeout(serverSyncTimer);
  serverSyncTimer = setTimeout(syncStateToServer, SERVER_SYNC_DEBOUNCE_MS);
}

async function syncStateToServer() {
  if (!el.dbStatus) return;
  try {
    el.dbStatus.textContent = "DB 저장 중...";
    const res = await fetch(STATE_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...pinHeader() },
      body: JSON.stringify({
        user: currentUser,
        messages: state.messages,
        items: state.items,
        usage: state.usage,
        usageDate: state.usageDate,
      }),
    });

    if (res.status === 401) {
      el.dbStatus.textContent = "DB 저장 실패: PIN 필요";
      return;
    }
    el.dbStatus.textContent = res.ok ? `DB 저장됨 (${currentUser})` : "DB 저장 실패";
  } catch (_error) {
    el.dbStatus.textContent = "DB 연결 실패";
  }
}

async function loadUserFromServer(name, options = {}) {
  const cleanName = String(name || "").trim();
  if (!cleanName) return;

  currentUser = cleanName;
  localStorage.setItem(USER_STORAGE_KEY, currentUser);
  if (el.userName) el.userName.value = currentUser;

  try {
    if (el.dbStatus) el.dbStatus.textContent = "DB 불러오는 중...";

    await fetch(USERS_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: currentUser }),
    });

    let [stateRes, settingsRes] = await Promise.all([
      fetch(`${STATE_ENDPOINT}?user=${encodeURIComponent(currentUser)}`, { headers: pinHeader() }),
      fetch(`${SETTINGS_ENDPOINT}?user=${encodeURIComponent(currentUser)}`, { headers: pinHeader() }),
    ]);

    if (stateRes.status === 401 || settingsRes.status === 401) {
      const errBody = await stateRes.clone().json().catch(() => null);
      const needsLogin = String(errBody?.error || "").includes("로그인");

      if (needsLogin) {
        if (el.dbStatus) el.dbStatus.textContent = "이 계정은 로그인이 필요합니다";
        if (el.authStatus) el.authStatus.textContent = `"${currentUser}" 계정은 로그인이 필요합니다`;
        return;
      }

      const pin = window.prompt(`"${currentUser}" 계정은 PIN으로 보호되어 있습니다. PIN을 입력하세요.`) || "";
      setStoredPin(currentUser, pin);
      [stateRes, settingsRes] = await Promise.all([
        fetch(`${STATE_ENDPOINT}?user=${encodeURIComponent(currentUser)}`, { headers: pinHeader() }),
        fetch(`${SETTINGS_ENDPOINT}?user=${encodeURIComponent(currentUser)}`, { headers: pinHeader() }),
      ]);

      if (stateRes.status === 401) {
        if (el.dbStatus) el.dbStatus.textContent = "PIN이 올바르지 않습니다";
        return;
      }
    }

    if (stateRes.ok) {
      const serverState = await stateRes.json();
      const hasServerData = (serverState?.messages?.length || 0) > 0 || (serverState?.items?.length || 0) > 0;
      if (hasServerData || !options.silent) {
        state.messages = Array.isArray(serverState?.messages) ? serverState.messages : [];
        state.items = Array.isArray(serverState?.items) ? serverState.items : [];
        state.usage = Number.isFinite(serverState?.usage) ? serverState.usage : 0;
        state.usageDate = serverState?.usageDate || todayKey();
        localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      }
    }

    if (settingsRes.ok) {
      const serverSettings = await settingsRes.json();
      userSettings = {
        model: serverSettings?.model || MODEL,
        temperature: Number.isFinite(serverSettings?.temperature) ? serverSettings.temperature : 0.3,
        maxTokens: Number.isFinite(serverSettings?.maxTokens) ? serverSettings.maxTokens : 700,
      };
      applySettingsToForm();
    }

    if (el.dbStatus) el.dbStatus.textContent = `DB 연결됨 (${currentUser})`;
    render();
  } catch (_error) {
    if (el.dbStatus) el.dbStatus.textContent = "DB 연결 실패 (로컬 저장만 사용)";
  }
}

function applySettingsToForm() {
  if (el.settingsModel) el.settingsModel.value = userSettings.model || MODEL;
  if (el.settingsTemperature) el.settingsTemperature.value = String(userSettings.temperature ?? 0.3);
  if (el.settingsMaxTokens) el.settingsMaxTokens.value = String(userSettings.maxTokens ?? 700);
}

async function saveUserSettings() {
  const payload = {
    user: currentUser,
    model: (el.settingsModel?.value || MODEL).trim(),
    temperature: Number(el.settingsTemperature?.value),
    maxTokens: Number(el.settingsMaxTokens?.value),
  };

  try {
    if (el.settingsStatus) el.settingsStatus.textContent = "저장 중...";
    const res = await fetch(SETTINGS_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...pinHeader() },
      body: JSON.stringify(payload),
    });

    if (res.status === 401) {
      if (el.settingsStatus) el.settingsStatus.textContent = "저장 실패: PIN이 필요합니다";
      return;
    }

    if (res.ok) {
      const saved = await res.json();
      userSettings = saved;
      applySettingsToForm();
      if (el.settingsStatus) el.settingsStatus.textContent = "저장됨";
    } else if (el.settingsStatus) {
      el.settingsStatus.textContent = "저장 실패";
    }
  } catch (_error) {
    if (el.settingsStatus) el.settingsStatus.textContent = "저장 실패 (네트워크)";
  }
}

function pinHeader() {
  if (authToken && authUser === currentUser) {
    return { Authorization: `Bearer ${authToken}` };
  }
  const pin = getStoredPin(currentUser);
  return pin ? { "x-user-pin": pin } : {};
}

async function registerAccount() {
  const username = (el.authUsername?.value || "").trim();
  const password = el.authPassword?.value || "";
  if (!username || !password) {
    if (el.authStatus) el.authStatus.textContent = "아이디/비밀번호를 입력하세요";
    return;
  }

  try {
    if (el.authStatus) el.authStatus.textContent = "가입 중...";
    const res = await fetch(`${AUTH_ENDPOINT}/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const data = await res.json().catch(() => null);

    if (!res.ok) {
      if (el.authStatus) el.authStatus.textContent = data?.error || "회원가입 실패";
      return;
    }

    applyAuthSession(data.user, data.token);
    await loadUserFromServer(data.user);
    if (el.authStatus) el.authStatus.textContent = `${data.user}님, 가입 완료`;
  } catch (_error) {
    if (el.authStatus) el.authStatus.textContent = "회원가입 실패 (네트워크)";
  }
}

async function loginAccount() {
  const username = (el.authUsername?.value || "").trim();
  const password = el.authPassword?.value || "";
  if (!username || !password) {
    if (el.authStatus) el.authStatus.textContent = "아이디/비밀번호를 입력하세요";
    return;
  }

  try {
    if (el.authStatus) el.authStatus.textContent = "로그인 중...";
    const res = await fetch(`${AUTH_ENDPOINT}/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const data = await res.json().catch(() => null);

    if (!res.ok) {
      if (el.authStatus) el.authStatus.textContent = data?.error || "로그인 실패";
      return;
    }

    applyAuthSession(data.user, data.token);
    await loadUserFromServer(data.user);
    if (el.authStatus) el.authStatus.textContent = `${data.user}님, 로그인됨`;
  } catch (_error) {
    if (el.authStatus) el.authStatus.textContent = "로그인 실패 (네트워크)";
  }
}

async function logoutAccount() {
  try {
    await fetch(`${AUTH_ENDPOINT}/logout`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...pinHeader() },
    });
  } catch (_error) {
    // 네트워크 오류가 나도 로컬 세션은 정리한다.
  }

  authToken = "";
  authUser = "";
  sessionStorage.removeItem(AUTH_TOKEN_KEY);
  sessionStorage.removeItem(AUTH_USER_KEY);
  if (el.authPassword) el.authPassword.value = "";
  refreshAuthUi();
  if (el.dbStatus) el.dbStatus.textContent = "로그아웃됨 (로컬 저장만 사용)";
}

function applyAuthSession(user, token) {
  authUser = user;
  authToken = token;
  currentUser = user;
  sessionStorage.setItem(AUTH_USER_KEY, user);
  sessionStorage.setItem(AUTH_TOKEN_KEY, token);
  localStorage.setItem(USER_STORAGE_KEY, user);
  if (el.userName) el.userName.value = user;
  if (el.authPassword) el.authPassword.value = "";
  refreshAuthUi();
}

function refreshAuthUi() {
  const loggedIn = Boolean(authToken && authUser);
  if (el.authStatus) {
    el.authStatus.textContent = loggedIn ? `로그인됨: ${authUser}` : "로그인 안 함";
  }
  el.authUsername?.classList.toggle("is-hidden", loggedIn);
  el.authPassword?.classList.toggle("is-hidden", loggedIn);
  el.authLogin?.classList.toggle("is-hidden", loggedIn);
  el.authRegister?.classList.toggle("is-hidden", loggedIn);
  el.authLogout?.classList.toggle("is-hidden", !loggedIn);
}

function getStoredPin(user) {
  return sessionStorage.getItem(PIN_STORAGE_PREFIX + user) || "";
}

function setStoredPin(user, pin) {
  if (pin) {
    sessionStorage.setItem(PIN_STORAGE_PREFIX + user, pin);
  } else {
    sessionStorage.removeItem(PIN_STORAGE_PREFIX + user);
  }
}

async function saveUserPin() {
  const oldPin = el.settingsOldPin?.value || "";
  const newPin = el.settingsNewPin?.value || "";

  if (newPin.trim().length < 4) {
    if (el.pinStatus) el.pinStatus.textContent = "PIN은 4자 이상이어야 합니다";
    return;
  }

  try {
    if (el.pinStatus) el.pinStatus.textContent = "저장 중...";
    const res = await fetch(`${USERS_ENDPOINT}/pin`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: currentUser, oldPin, newPin }),
    });

    if (res.ok) {
      setStoredPin(currentUser, newPin);
      if (el.settingsOldPin) el.settingsOldPin.value = "";
      if (el.settingsNewPin) el.settingsNewPin.value = "";
      if (el.pinStatus) el.pinStatus.textContent = "PIN이 설정되었습니다";
    } else {
      const data = await res.json().catch(() => null);
      if (el.pinStatus) el.pinStatus.textContent = data?.error || "PIN 저장 실패";
    }
  } catch (_error) {
    if (el.pinStatus) el.pinStatus.textContent = "PIN 저장 실패 (네트워크)";
  }
}

function applyFontSize(size) {
  const value = ["small", "medium", "large"].includes(size) ? size : "medium";
  document.documentElement.dataset.fontsize = value;
  localStorage.setItem(FONT_SIZE_KEY, value);
  if (el.settingsFontSize) el.settingsFontSize.value = value;
}

function applyDensity(density) {
  const value = density === "compact" ? "compact" : "comfortable";
  document.documentElement.dataset.density = value;
  localStorage.setItem(DENSITY_KEY, value);
  if (el.settingsDensity) el.settingsDensity.value = value;
}

function quickSend(text) {
  el.input.value = text;
  send();
}

function exportDataAsJson() {
  const payload = {
    exportedAt: new Date().toISOString(),
    app: "Life Plan Scheduler AI",
    version: 1,
    data: {
      messages: state.messages,
      items: state.items,
      usage: state.usage,
      usageDate: state.usageDate,
    },
  };

  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const stamp = todayKey().replace(/-/g, "");
  a.href = url;
  a.download = `lps-export-${stamp}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function todayKey() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function formatRelativeTime(isoString) {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return "";
  const time = `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  const dateKey = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  return dateKey === todayKey() ? time : `${String(date.getMonth() + 1).padStart(2, "0")}/${String(date.getDate()).padStart(2, "0")} ${time}`;
}

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

window.quickSend = quickSend;
window.clearAll = clearAll;
window.exportDataAsJson = exportDataAsJson;
