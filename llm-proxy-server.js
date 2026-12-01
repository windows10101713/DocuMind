import "dotenv/config";
import express from "express";
import cors from "cors";
import rateLimit from "express-rate-limit";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ensureUser, listUsers, getState, saveState, getSettings, saveSettings, userHasPin, verifyPin, setPin, registerUser, verifyPassword, userHasPassword, createSession, validateSession, deleteSession } from "./db.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const app = express();
const port = Number(process.env.PORT || 8787);

const defaultModel = process.env.AZURE_OPENAI_DEPLOYMENT || "gpt-4o-mini";
const azureEndpoint = (process.env.AZURE_OPENAI_ENDPOINT || "").replace(/\/$/, "");
const azureKey = process.env.AZURE_OPENAI_KEY || "";
const azureApiVersion = process.env.AZURE_OPENAI_API_VERSION || "2024-02-15-preview";
const proxyMaxRetries = clampInt(process.env.PROXY_MAX_RETRIES, 2, 1, 5);
const allowedOrigin = process.env.ALLOWED_ORIGIN || "http://localhost:8000";

app.use(cors({ origin: allowedOrigin }));
app.use(express.json({ limit: "1mb" }));
// 프론트(index.html/main.js/main.css)를 같은 서버에서 함께 서빙해 동일 오리진으로 동작하게 한다.
app.use(express.static(__dirname));

// 외부 API 남용(비용 소진/DoS)을 막기 위한 기본 요청 제한
const chatLimiter = rateLimit({ windowMs: 60_000, max: 20, standardHeaders: true, legacyHeaders: false });
const researchLimiter = rateLimit({ windowMs: 60_000, max: 30, standardHeaders: true, legacyHeaders: false });
const stateLimiter = rateLimit({ windowMs: 60_000, max: 60, standardHeaders: true, legacyHeaders: false });
const authLimiter = rateLimit({ windowMs: 60_000, max: 10, standardHeaders: true, legacyHeaders: false });

function getBearerToken(req) {
  const header = String(req.headers["authorization"] || "");
  const match = header.match(/^Bearer\s+(.+)$/i);
  return match ? match[1].trim() : "";
}

// 비밀번호 계정(세션 토큰)을 우선 확인하고, 없으면 구 버전 PIN 방식을 허용한다.
function requireAccess(userField) {
  return (req, res, next) => {
    const user = String((userField === "query" ? req.query?.user : req.body?.user) || "").trim();
    if (!user) return res.status(400).json({ error: "user is required" });

    if (userHasPassword(user)) {
      const token = getBearerToken(req);
      const sessionUser = validateSession(token);
      if (!sessionUser || sessionUser !== user) {
        return res.status(401).json({ error: "로그인이 필요합니다" });
      }
      return next();
    }

    if (userHasPin(user)) {
      const pin = String(req.headers["x-user-pin"] || "");
      if (!verifyPin(user, pin)) {
        return res.status(401).json({ error: "PIN이 필요하거나 일치하지 않습니다" });
      }
    }

    next();
  };
}

app.get("/api/research", researchLimiter, async (req, res) => {
  const query = String(req.query?.q || req.query?.query || "").trim().slice(0, 300);
  if (!query) {
    return res.status(400).json({ error: "query is required" });
  }

  try {
    const result = await collectResearch(query);
    return res.json(result);
  } catch (error) {
    return res.status(500).json({
      error: error instanceof Error ? error.message : "research failed",
    });
  }
});

app.get("/health", (_req, res) => {
  res.json({
    ok: true,
    providers: {
      azure: { endpoint: azureEndpoint, configured: Boolean(azureKey) },
    },
  });
});

app.get("/api/users", (_req, res) => {
  try {
    return res.json({ users: listUsers() });
  } catch (error) {
    return res.status(500).json({ error: error instanceof Error ? error.message : "failed to list users" });
  }
});

app.post("/api/users", (req, res) => {
  try {
    const name = ensureUser(req.body?.name);
    const pin = req.body?.pin;
    if (pin && !userHasPin(name)) {
      setPin(name, pin);
    }
    return res.json({ name, hasPin: userHasPin(name) });
  } catch (error) {
    return res.status(400).json({ error: error instanceof Error ? error.message : "invalid user" });
  }
});

app.post("/api/users/pin", (req, res) => {
  const name = String(req.body?.name || "").trim();
  if (!name) return res.status(400).json({ error: "user is required" });
  try {
    setPin(name, req.body?.newPin, req.body?.oldPin);
    return res.json({ ok: true });
  } catch (error) {
    return res.status(400).json({ error: error instanceof Error ? error.message : "failed to set pin" });
  }
});

app.post("/api/auth/register", authLimiter, (req, res) => {
  try {
    const name = registerUser(req.body?.username, req.body?.password);
    const token = createSession(name);
    return res.json({ user: name, token });
  } catch (error) {
    return res.status(400).json({ error: error instanceof Error ? error.message : "회원가입 실패" });
  }
});

app.post("/api/auth/login", authLimiter, (req, res) => {
  const name = String(req.body?.username || "").trim();
  const password = String(req.body?.password || "");
  if (!name || !password) return res.status(400).json({ error: "아이디/비밀번호를 입력하세요" });

  if (!verifyPassword(name, password)) {
    return res.status(401).json({ error: "아이디 또는 비밀번호가 올바르지 않습니다" });
  }

  const token = createSession(name);
  return res.json({ user: name, token });
});

app.post("/api/auth/logout", (req, res) => {
  deleteSession(getBearerToken(req) || req.body?.token);
  return res.json({ ok: true });
});

app.get("/api/state", stateLimiter, requireAccess("query"), (req, res) => {
  const user = String(req.query?.user || "").trim();
  try {
    return res.json(getState(user));
  } catch (error) {
    return res.status(500).json({ error: error instanceof Error ? error.message : "failed to load state" });
  }
});

app.post("/api/state", stateLimiter, requireAccess("body"), (req, res) => {
  const user = String(req.body?.user || "").trim();
  try {
    saveState(user, req.body);
    return res.json({ ok: true });
  } catch (error) {
    return res.status(500).json({ error: error instanceof Error ? error.message : "failed to save state" });
  }
});

app.get("/api/settings", stateLimiter, requireAccess("query"), (req, res) => {
  const user = String(req.query?.user || "").trim();
  try {
    return res.json({ ...getSettings(user), hasPin: userHasPin(user), hasPassword: userHasPassword(user) });
  } catch (error) {
    return res.status(500).json({ error: error instanceof Error ? error.message : "failed to load settings" });
  }
});

app.post("/api/settings", stateLimiter, requireAccess("body"), (req, res) => {
  const user = String(req.body?.user || "").trim();
  try {
    return res.json(saveSettings(user, req.body));
  } catch (error) {
    return res.status(500).json({ error: error instanceof Error ? error.message : "failed to save settings" });
  }
});

app.post("/api/llm/chat", chatLimiter, async (req, res) => {
  const provider = (req.body?.provider || "azure").toLowerCase();
  const model = req.body?.model || defaultModel;
  const apiKey = req.body?.apiKey || "";
  const messages = Array.isArray(req.body?.messages) ? req.body.messages.slice(0, 40) : [];
  const temperature = Number.isFinite(req.body?.temperature) ? req.body.temperature : 0.3;
  const maxTokens = clampInt(req.body?.max_tokens, 1024, 128, 4096);

  if (!messages.length) {
    return res.status(400).json({ error: "messages is required" });
  }

  if (provider !== "azure") {
    return res.status(400).json({ error: "Only Azure OpenAI provider is supported" });
  }

  return handleAzureOpenAI(res, model, messages, temperature, maxTokens, apiKey);
});

async function handleAzureOpenAI(res, deploymentName, messages, temperature, maxTokens, apiKey) {
  if (!azureEndpoint) {
    return res.status(400).json({ error: "Azure endpoint not configured" });
  }

  const effectiveKey = apiKey || azureKey;
  if (!effectiveKey) {
    return res.status(400).json({ error: "Azure API key not provided or configured" });
  }

  const url = `${azureEndpoint}/openai/deployments/${deploymentName}/chat/completions?api-version=${azureApiVersion}`;

  for (let attempt = 1; attempt <= proxyMaxRetries; attempt += 1) {
    try {
      const response = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "api-key": effectiveKey,
        },
        body: JSON.stringify({
          messages,
          temperature,
          max_tokens: maxTokens,
        }),
      });

      const rawBody = await response.text();
      const data = tryParseJson(rawBody);
      const retryAfterMs = parseRetryAfterMs(response.headers.get("retry-after"));

      if (response.ok) {
        const content = data?.choices?.[0]?.message?.content || "";
        return res.json({
          content,
          usage: data?.usage
            ? {
                prompt_tokens: data.usage.prompt_tokens ?? null,
                completion_tokens: data.usage.completion_tokens ?? null,
              }
            : null,
          model: deploymentName,
        });
      }

      const message = data?.error?.message || `Azure OpenAI call failed (${response.status})`;

      // 429는 실제 대기시간이 길어 서버에서 블로킹 재시도하지 않고 즉시 반환한다.
      // 클라이언트가 retryAfterMs로 단 한 번만 실제 대기 후 재시도한다.
      const shouldRetry = response.status >= 500 && attempt < proxyMaxRetries;

      if (shouldRetry) {
        await delay(computeBackoffMs(attempt, 0));
        continue;
      }

      return res.status(response.status).json({
        error: message,
        status: response.status,
        retryAfterMs,
        attempt,
      });
    } catch (error) {
      if (attempt < proxyMaxRetries) {
        await delay(computeBackoffMs(attempt, 0));
        continue;
      }

      return res.status(502).json({
        error: error instanceof Error ? error.message : "Azure OpenAI proxy error",
        status: 502,
        attempt,
      });
    }
  }
}

function tryParseJson(text) {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch (_error) {
    return null;
  }
}

function parseRetryAfterMs(value) {
  if (!value) return 0;
  const seconds = Number(value);
  if (Number.isFinite(seconds) && seconds > 0) {
    return Math.min(seconds * 1000, 30000);
  }

  const dateMs = Date.parse(value);
  if (Number.isFinite(dateMs)) {
    const delta = dateMs - Date.now();
    return delta > 0 ? Math.min(delta, 30000) : 0;
  }

  return 0;
}

function computeBackoffMs(attempt, retryAfterMs) {
  if (retryAfterMs > 0) return retryAfterMs;
  const base = 1200;
  const jitter = Math.floor(Math.random() * 350);
  return Math.min(base * 2 ** (attempt - 1) + jitter, 12000);
}

function clampInt(value, fallback, min, max) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  const i = Math.trunc(n);
  return Math.min(max, Math.max(min, i));
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function collectResearch(query) {
  const normalized = normalizeQuery(query);

  if (isWeatherQuery(normalized)) {
    const weatherResults = await fetchWeatherByQuery(normalized);
    if (weatherResults.length) {
      return {
        query,
        fetchedAt: new Date().toISOString(),
        sourceCount: weatherResults.length,
        sources: weatherResults,
      };
    }
  }

  if (isLocalPlaceQuery(normalized)) {
    const placeResults = await fetchOpenStreetMapPlaces(normalized);
    if (placeResults.length) {
      return {
        query,
        fetchedAt: new Date().toISOString(),
        sourceCount: placeResults.length,
        sources: placeResults,
      };
    }
  }

  const [wiki, duckApi, duckHtml, hn] = await Promise.all([
    fetchWikipedia(normalized),
    fetchDuckDuckGo(normalized),
    fetchDuckDuckGoHtml(normalized),
    fetchHackerNews(normalized),
  ]);

  const candidates = dedupeSources([...duckHtml, ...duckApi, ...wiki, ...hn]);
  const sources = rankSourcesByRelevance(candidates, normalized).slice(0, 10);
  return {
    query,
    fetchedAt: new Date().toISOString(),
    sourceCount: sources.length,
    sources,
  };
}

function isWeatherQuery(query) {
  const q = String(query || "").toLowerCase();
  const weatherWords = ["날씨", "기온", "비", "눈", "강수", "온도", "습도", "체감"];
  return weatherWords.some((w) => q.includes(w));
}

async function fetchWeatherByQuery(query) {
  const cityKo = extractWeatherCity(query) || "서울";
  const location = await resolveWeatherLocation(cityKo);
  if (!location) return [];

  const weatherUrl = new URL("https://api.open-meteo.com/v1/forecast");
  weatherUrl.searchParams.set("latitude", String(location.latitude));
  weatherUrl.searchParams.set("longitude", String(location.longitude));
  weatherUrl.searchParams.set("current", "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m,precipitation");
  weatherUrl.searchParams.set("daily", "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max");
  weatherUrl.searchParams.set("timezone", "Asia/Seoul");
  weatherUrl.searchParams.set("forecast_days", "2");

  const weather = await fetchJsonWithTimeout(weatherUrl.toString(), 9000);
  const current = weather?.current;
  const daily = weather?.daily;
  if (!current || !daily) return [];

  const summary = [
    `${location.displayName} 현재 ${Number(current.temperature_2m).toFixed(1)}°C`,
    `체감 ${Number(current.apparent_temperature).toFixed(1)}°C`,
    `습도 ${Number(current.relative_humidity_2m)}%`,
    `강수 ${Number(current.precipitation).toFixed(1)}mm`,
    `풍속 ${Number(current.wind_speed_10m).toFixed(1)}km/h`,
    `상태 ${weatherCodeToKorean(current.weather_code)}`,
  ].join(" / ");

  const todayMin = Number(daily.temperature_2m_min?.[0]);
  const todayMax = Number(daily.temperature_2m_max?.[0]);
  const todayRainProb = Number(daily.precipitation_probability_max?.[0]);

  return [
    {
      source: "open-meteo",
      title: `${location.displayName} 오늘 날씨`,
      snippet: summary,
      url: `https://www.openstreetmap.org/?mlat=${location.latitude}&mlon=${location.longitude}#map=10/${location.latitude}/${location.longitude}`,
      city: location.displayName,
      country: location.country || "",
      timezone: weather.timezone || "Asia/Seoul",
      current: {
        temperature: Number(current.temperature_2m),
        apparentTemperature: Number(current.apparent_temperature),
        humidity: Number(current.relative_humidity_2m),
        precipitation: Number(current.precipitation),
        windSpeed: Number(current.wind_speed_10m),
        weatherCode: Number(current.weather_code),
        weatherText: weatherCodeToKorean(current.weather_code),
      },
      today: {
        min: Number.isFinite(todayMin) ? todayMin : null,
        max: Number.isFinite(todayMax) ? todayMax : null,
        rainProb: Number.isFinite(todayRainProb) ? todayRainProb : null,
      },
    },
  ];
}

async function resolveWeatherLocation(cityKo) {
  const normalized = String(cityKo || "서울").trim();
  const preset = WEATHER_CITY_PRESET[normalized] || WEATHER_CITY_PRESET.서울;

  const geoUrl = new URL("https://geocoding-api.open-meteo.com/v1/search");
  geoUrl.searchParams.set("name", preset.queryName);
  geoUrl.searchParams.set("count", "1");
  geoUrl.searchParams.set("format", "json");

  const geo = await fetchJsonWithTimeout(geoUrl.toString(), 9000);
  const place = Array.isArray(geo?.results) && geo.results.length ? geo.results[0] : null;
  if (place?.latitude && place?.longitude) {
    return {
      latitude: place.latitude,
      longitude: place.longitude,
      displayName: normalized,
      country: place.country || "",
    };
  }

  return {
    latitude: preset.latitude,
    longitude: preset.longitude,
    displayName: normalized,
    country: "Korea",
  };
}

function extractWeatherCity(query) {
  const q = String(query || "");
  const cities = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "수원", "세종", "제주", "강릉", "전주", "청주", "천안"];
  const found = cities.find((c) => q.includes(c));
  return found || "";
}

function weatherCodeToKorean(code) {
  const n = Number(code);
  if (n === 0) return "맑음";
  if ([1, 2].includes(n)) return "부분적으로 흐림";
  if (n === 3) return "흐림";
  if ([45, 48].includes(n)) return "안개";
  if ([51, 53, 55, 56, 57].includes(n)) return "이슬비";
  if ([61, 63, 65, 66, 67, 80, 81, 82].includes(n)) return "비";
  if ([71, 73, 75, 77, 85, 86].includes(n)) return "눈";
  if ([95, 96, 99].includes(n)) return "뇌우";
  return "변동";
}

const WEATHER_CITY_PRESET = {
  서울: { queryName: "Seoul", latitude: 37.5665, longitude: 126.978 },
  부산: { queryName: "Busan", latitude: 35.1796, longitude: 129.0756 },
  대구: { queryName: "Daegu", latitude: 35.8714, longitude: 128.6014 },
  인천: { queryName: "Incheon", latitude: 37.4563, longitude: 126.7052 },
  광주: { queryName: "Gwangju", latitude: 35.1595, longitude: 126.8526 },
  대전: { queryName: "Daejeon", latitude: 36.3504, longitude: 127.3845 },
  울산: { queryName: "Ulsan", latitude: 35.5384, longitude: 129.3114 },
  수원: { queryName: "Suwon", latitude: 37.2636, longitude: 127.0286 },
  세종: { queryName: "Sejong", latitude: 36.48, longitude: 127.289 },
  제주: { queryName: "Jeju", latitude: 33.4996, longitude: 126.5312 },
  강릉: { queryName: "Gangneung", latitude: 37.7519, longitude: 128.8761 },
  전주: { queryName: "Jeonju", latitude: 35.8242, longitude: 127.148 },
  청주: { queryName: "Cheongju", latitude: 36.6424, longitude: 127.489 },
  천안: { queryName: "Cheonan", latitude: 36.8151, longitude: 127.1139 },
};

async function fetchWikipedia(query) {
  const url = new URL("https://ko.wikipedia.org/w/api.php");
  url.searchParams.set("action", "query");
  url.searchParams.set("list", "search");
  url.searchParams.set("srsearch", query);
  url.searchParams.set("format", "json");
  url.searchParams.set("utf8", "1");
  url.searchParams.set("srlimit", "3");
  url.searchParams.set("origin", "*");

  const data = await fetchJsonWithTimeout(url.toString(), 8000);
  const items = Array.isArray(data?.query?.search) ? data.query.search : [];

  return items.map((item) => ({
    source: "wikipedia",
    title: String(item?.title || "위키백과 항목"),
    snippet: stripHtml(String(item?.snippet || "")),
    url: `https://ko.wikipedia.org/wiki/${encodeURIComponent(String(item?.title || ""))}`,
  }));
}

async function fetchDuckDuckGo(query) {
  const url = new URL("https://api.duckduckgo.com/");
  url.searchParams.set("q", query);
  url.searchParams.set("format", "json");
  url.searchParams.set("no_html", "1");
  url.searchParams.set("skip_disambig", "1");

  const data = await fetchJsonWithTimeout(url.toString(), 8000);
  const related = Array.isArray(data?.RelatedTopics) ? data.RelatedTopics : [];
  const flat = [];

  for (const item of related) {
    if (item?.Text && item?.FirstURL) {
      flat.push(item);
      continue;
    }
    const nested = Array.isArray(item?.Topics) ? item.Topics : [];
    for (const t of nested) {
      if (t?.Text && t?.FirstURL) flat.push(t);
    }
  }

  return flat.slice(0, 3).map((item) => ({
    source: "duckduckgo",
    title: String(item?.Text || "검색 결과").slice(0, 80),
    snippet: String(item?.Text || ""),
    url: String(item?.FirstURL || ""),
  }));
}

async function fetchDuckDuckGoHtml(query) {
  const url = `https://duckduckgo.com/html/?q=${encodeURIComponent(query)}`;
  const html = await fetchTextWithTimeout(url, 9000);
  if (!html) return [];

  const blocks = [...html.matchAll(/<div class="result__body">([\s\S]*?)<\/div>\s*<\/div>/g)].slice(0, 5);
  const items = [];

  for (const block of blocks) {
    const raw = block?.[1] || "";
    const titleMatch = raw.match(/class="result__a"[^>]*href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/);
    const snippetMatch = raw.match(/class="result__snippet"[^>]*>([\s\S]*?)<\/a>|class="result__snippet"[^>]*>([\s\S]*?)<\/div>/);

    const href = titleMatch?.[1] ? decodeDuckUrl(titleMatch[1]) : "";
    const title = stripHtml(titleMatch?.[2] || "").trim();
    const snippet = stripHtml(snippetMatch?.[1] || snippetMatch?.[2] || "").trim();

    if (!title || !href) continue;
    items.push({
      source: "duckduckgo-html",
      title,
      snippet,
      url: href,
    });
  }

  return items;
}

async function fetchHackerNews(query) {
  const url = new URL("https://hn.algolia.com/api/v1/search");
  url.searchParams.set("query", query);
  url.searchParams.set("tags", "story");
  url.searchParams.set("hitsPerPage", "2");

  const data = await fetchJsonWithTimeout(url.toString(), 8000);
  const hits = Array.isArray(data?.hits) ? data.hits : [];
  return hits
    .filter((hit) => hit?.title)
    .map((hit) => ({
      source: "hackernews",
      title: String(hit.title),
      snippet: `HN points ${Number(hit?.points || 0)} / comments ${Number(hit?.num_comments || 0)}`,
      url: String(hit?.url || hit?.story_url || `https://news.ycombinator.com/item?id=${hit?.objectID || ""}`),
    }));
}

async function fetchJsonWithTimeout(url, timeoutMs, headers = undefined) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { signal: controller.signal, headers });
    if (!res.ok) {
      return null;
    }
    return await res.json();
  } catch (_error) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function fetchTextWithTimeout(url, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      signal: controller.signal,
      headers: {
        "user-agent": "Mozilla/5.0",
      },
    });
    if (!res.ok) return "";
    return await res.text();
  } catch (_error) {
    return "";
  } finally {
    clearTimeout(timer);
  }
}

function decodeDuckUrl(url) {
  try {
    const u = new URL(url, "https://duckduckgo.com");
    const uddg = u.searchParams.get("uddg");
    return uddg ? decodeURIComponent(uddg) : u.toString();
  } catch (_error) {
    return url;
  }
}

function dedupeSources(list) {
  const seen = new Set();
  const out = [];
  for (const item of list) {
    const key = `${item?.url || ""}::${item?.title || ""}`;
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(item);
  }
  return out;
}

function stripHtml(text) {
  return String(text || "")
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function normalizeQuery(query) {
  return String(query || "")
    .replace(/인터넷으로|인터넷|찾아줘|알려줘|추천해줘|조사해줘|정리해줘|좀|제발/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function isLocalPlaceQuery(query) {
  const q = query.toLowerCase();
  const placeWords = ["편의점", "카페", "약국", "병원", "식당", "맛집", "주유소", "역", "마트"];
  const localWords = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "수원", "강남", "홍대", "잠실", "역"];
  const hasPlace = placeWords.some((w) => q.includes(w));
  const hasLocal = localWords.some((w) => q.includes(w));
  return hasPlace && hasLocal;
}

async function fetchOpenStreetMapPlaces(query) {
  const placeQuery = buildPlaceSearchQuery(query);
  const url = new URL("https://nominatim.openstreetmap.org/search");
  url.searchParams.set("q", placeQuery);
  url.searchParams.set("format", "jsonv2");
  url.searchParams.set("limit", "8");
  url.searchParams.set("addressdetails", "1");
  url.searchParams.set("accept-language", "ko");

  const data = await fetchJsonWithTimeout(url.toString(), 9000, {
    "user-agent": "lps-research-bot/1.0",
  });
  const list = Array.isArray(data) ? data : [];
  return list
    .filter((x) => x?.display_name)
    .map((x) => ({
      source: "openstreetmap",
      title: String(x.name || x.display_name.split(",")[0] || "장소"),
      snippet: String(x.display_name || ""),
      url: `https://www.openstreetmap.org/?mlat=${x.lat}&mlon=${x.lon}#map=17/${x.lat}/${x.lon}`,
      lat: x.lat,
      lon: x.lon,
      category: x.category || "",
      type: x.type || "",
    }));
}

function buildPlaceSearchQuery(query) {
  const q = String(query || "").toLowerCase();
  const regions = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "수원", "강남", "홍대", "잠실"];
  const places = ["편의점", "카페", "약국", "병원", "식당", "맛집", "주유소", "마트", "역"];

  const region = regions.find((r) => q.includes(r)) || "";
  const place = places.find((p) => q.includes(p)) || "";
  if (region && place) {
    return `${region} ${place}`;
  }

  return q
    .replace(/의|에서|으로|로|근처|주변|찾아줘|알려줘|추천해줘|조사해줘/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function rankSourcesByRelevance(sources, query) {
  const terms = extractQueryTerms(query);
  if (!terms.length) return sources;

  const scored = sources
    .map((s) => {
      const title = String(s?.title || "").toLowerCase();
      const snippet = String(s?.snippet || "").toLowerCase();
      let score = 0;
      for (const t of terms) {
        if (title.includes(t)) score += 3;
        if (snippet.includes(t)) score += 1;
      }
      return { ...s, _score: score };
    })
    .sort((a, b) => b._score - a._score);

  const filtered = scored.filter((s) => s._score > 0);
  return (filtered.length ? filtered : scored).map(({ _score, ...rest }) => rest);
}

function extractQueryTerms(query) {
  const stop = new Set(["가는", "가는법", "방법", "정보", "정리", "찾기", "검색", "추천", "비교"]);
  return String(query || "")
    .toLowerCase()
    .split(/\s+/)
    .map((w) => w.trim())
    .filter((w) => w.length >= 2 && !stop.has(w));
}

app.listen(port, () => {
  console.log(`[LLM Proxy] listening on http://localhost:${port}`);
  console.log(`[LLM Proxy] provider: Azure OpenAI only`);
});
