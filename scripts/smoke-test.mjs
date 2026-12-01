const BASE = process.env.SMOKE_BASE_URL || "http://localhost:8787";
const TIMEOUT_MS = 12000;

function fail(message) {
  throw new Error(message);
}

async function fetchJson(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(`${BASE}${path}`, { ...options, signal: controller.signal });
    const text = await res.text();
    let json = null;
    try {
      json = text ? JSON.parse(text) : null;
    } catch (_error) {
      json = null;
    }
    return { ok: res.ok, status: res.status, json, text };
  } finally {
    clearTimeout(timer);
  }
}

async function waitForHealth(maxAttempts = 40) {
  for (let i = 0; i < maxAttempts; i += 1) {
    try {
      const result = await fetchJson("/health");
      if (result.ok && result.json?.ok) return result.json;
    } catch (_error) {
      // retry
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  fail("health endpoint not ready");
}

function hasSource(sources, name) {
  return Array.isArray(sources) && sources.some((s) => s?.source === name);
}

async function run() {
  console.log(`[smoke] base: ${BASE}`);
  const health = await waitForHealth();
  console.log("[smoke] health ok");

  const weather = await fetchJson("/api/research?q=%EC%98%A4%EB%8A%98%20%EB%82%A0%EC%94%A8");
  if (!weather.ok) fail(`weather research failed: ${weather.status}`);
  if (!hasSource(weather.json?.sources, "open-meteo")) {
    fail("weather research missing open-meteo source");
  }
  console.log("[smoke] weather routing ok");

  const places = await fetchJson("/api/research?q=%EB%8C%80%EA%B5%AC%EC%9D%98%20%ED%8E%B8%EC%9D%98%EC%A0%90%20%EC%B0%BE%EC%95%84%EC%A4%98");
  if (!places.ok) fail(`place research failed: ${places.status}`);
  if (!hasSource(places.json?.sources, "openstreetmap")) {
    fail("place research missing openstreetmap source");
  }
  console.log("[smoke] place routing ok");

  const generic = await fetchJson("/api/research?q=2026%20AI%20study%20apps%20comparison");
  if (!generic.ok) fail(`generic research failed: ${generic.status}`);
  if (!Array.isArray(generic.json?.sources) || generic.json.sources.length === 0) {
    fail("generic research has no sources");
  }
  console.log("[smoke] generic research ok");

  const azureConfigured = Boolean(health?.providers?.azure?.configured);
  if (azureConfigured) {
    const chatBody = {
      provider: "azure",
      messages: [
        { role: "system", content: "간결하게 한 줄로 답해." },
        { role: "user", content: "헬로" },
      ],
      temperature: 0.2,
      max_tokens: 80,
    };

    const chat = await fetchJson("/api/llm/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(chatBody),
    });

    if (!chat.ok) fail(`chat endpoint failed: ${chat.status}`);
    if (!chat.json?.content || typeof chat.json.content !== "string") {
      fail("chat endpoint returned empty content");
    }
    console.log("[smoke] chat endpoint ok");
  } else {
    console.log("[smoke] azure not configured -> chat test skipped");
  }

  await runAuthFlow();

  console.log("[smoke] all checks passed");
}

async function runAuthFlow() {
  const suffix = Date.now().toString(36);
  const username = `smoketest_${suffix}`;
  const password = "smoke-pass-1";

  const register = await fetchJson("/api/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!register.ok || !register.json?.token) fail(`auth register failed: ${register.status}`);
  console.log("[smoke] auth register ok");

  const noToken = await fetchJson(`/api/state?user=${encodeURIComponent(username)}`);
  if (noToken.status !== 401) fail(`expected 401 without session token, got ${noToken.status}`);
  console.log("[smoke] auth access-control (no token) ok");

  const login = await fetchJson("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!login.ok || !login.json?.token) fail(`auth login failed: ${login.status}`);
  const token = login.json.token;
  console.log("[smoke] auth login ok");

  const authHeaders = { Authorization: `Bearer ${token}` };

  const withToken = await fetchJson(`/api/state?user=${encodeURIComponent(username)}`, { headers: authHeaders });
  if (!withToken.ok) fail(`state fetch with session token failed: ${withToken.status}`);
  console.log("[smoke] session-authorized state access ok");

  const saveState = await fetchJson("/api/state", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders },
    body: JSON.stringify({ user: username, messages: [], items: [], usage: 1, usageDate: "2026-01-01" }),
  });
  if (!saveState.ok) fail(`state save failed: ${saveState.status}`);
  console.log("[smoke] state save ok");

  const saveSettings = await fetchJson("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders },
    body: JSON.stringify({ user: username, model: "gpt-4.1-mini-gs", temperature: 0.4, maxTokens: 500 }),
  });
  if (!saveSettings.ok) fail(`settings save failed: ${saveSettings.status}`);
  console.log("[smoke] settings save ok");

  const logout = await fetchJson("/api/auth/logout", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders },
  });
  if (!logout.ok) fail(`logout failed: ${logout.status}`);

  const afterLogout = await fetchJson(`/api/state?user=${encodeURIComponent(username)}`, { headers: authHeaders });
  if (afterLogout.status !== 401) fail(`expected 401 after logout, got ${afterLogout.status}`);
  console.log("[smoke] logout revokes session ok");
}

run().catch((error) => {
  console.error(`[smoke] FAILED: ${error.message}`);
  process.exit(1);
});
