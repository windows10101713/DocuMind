import Database from "better-sqlite3";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DB_PATH = path.join(__dirname, "data.sqlite3");

const db = new Database(DB_PATH);
db.pragma("journal_mode = WAL");

db.exec(`
  CREATE TABLE IF NOT EXISTS users (
    name TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
  );

  CREATE TABLE IF NOT EXISTS user_state (
    user_name TEXT PRIMARY KEY REFERENCES users(name),
    messages TEXT NOT NULL DEFAULT '[]',
    items TEXT NOT NULL DEFAULT '[]',
    usage INTEGER NOT NULL DEFAULT 0,
    usage_date TEXT,
    updated_at TEXT NOT NULL
  );

  CREATE TABLE IF NOT EXISTS user_settings (
    user_name TEXT PRIMARY KEY REFERENCES users(name),
    model TEXT,
    temperature REAL,
    max_tokens INTEGER,
    updated_at TEXT NOT NULL
  );

  CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_name TEXT NOT NULL REFERENCES users(name),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
  );
`);

// 기존 DB에는 pin/password 컬럼이 없을 수 있으므로 안전하게 마이그레이션한다.
const userColumns = db.prepare("PRAGMA table_info(users)").all().map((c) => c.name);
if (!userColumns.includes("pin_hash")) {
  db.exec("ALTER TABLE users ADD COLUMN pin_hash TEXT");
}
if (!userColumns.includes("pin_salt")) {
  db.exec("ALTER TABLE users ADD COLUMN pin_salt TEXT");
}
if (!userColumns.includes("password_hash")) {
  db.exec("ALTER TABLE users ADD COLUMN password_hash TEXT");
}
if (!userColumns.includes("password_salt")) {
  db.exec("ALTER TABLE users ADD COLUMN password_salt TEXT");
}

const SESSION_TTL_MS = 7 * 24 * 60 * 60 * 1000;

const DEFAULT_SETTINGS = {
  model: "gpt-4.1-mini-gs",
  temperature: 0.3,
  maxTokens: 700,
};

export function ensureUser(name) {
  const cleanName = String(name || "").trim();
  if (!cleanName) throw new Error("user name is required");

  db.prepare("INSERT OR IGNORE INTO users (name, created_at) VALUES (?, ?)").run(
    cleanName,
    new Date().toISOString()
  );
  return cleanName;
}

export function listUsers() {
  return db.prepare("SELECT name, created_at AS createdAt FROM users ORDER BY created_at ASC").all();
}

export function userHasPin(name) {
  const row = db.prepare("SELECT pin_hash AS pinHash FROM users WHERE name = ?").get(name);
  return Boolean(row?.pinHash);
}

export function verifyPin(name, pin) {
  const row = db.prepare("SELECT pin_hash AS pinHash, pin_salt AS pinSalt FROM users WHERE name = ?").get(name);
  if (!row?.pinHash || !row?.pinSalt) return true; // PIN이 설정되지 않은 계정은 기존처럼 개방합니다.
  if (!pin) return false;
  const candidate = hashPin(pin, row.pinSalt);
  return safeEqual(candidate, row.pinHash);
}

export function setPin(name, newPin, oldPin) {
  ensureUser(name);
  const cleanNewPin = String(newPin || "").trim();
  if (cleanNewPin.length < 4) {
    throw new Error("PIN은 4자 이상이어야 합니다");
  }

  if (userHasPin(name) && !verifyPin(name, oldPin)) {
    throw new Error("기존 PIN이 일치하지 않습니다");
  }

  const salt = crypto.randomBytes(16).toString("hex");
  const pinHash = hashPin(cleanNewPin, salt);
  db.prepare("UPDATE users SET pin_hash = ?, pin_salt = ? WHERE name = ?").run(pinHash, salt, name);
}

function hashPin(pin, salt) {
  return crypto.scryptSync(String(pin), salt, 32).toString("hex");
}

function safeEqual(a, b) {
  const bufA = Buffer.from(String(a));
  const bufB = Buffer.from(String(b));
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

export function userHasPassword(name) {
  const row = db.prepare("SELECT password_hash AS passwordHash FROM users WHERE name = ?").get(name);
  return Boolean(row?.passwordHash);
}

export function registerUser(name, password) {
  const cleanName = String(name || "").trim();
  const cleanPassword = String(password || "");
  if (!/^[a-zA-Z0-9_\-\uac00-\ud7a3]{2,30}$/.test(cleanName)) {
    throw new Error("아이디는 2~30자 (한글/영문/숫자/_-)만 가능합니다");
  }
  if (cleanPassword.length < 6) {
    throw new Error("비밀번호는 6자 이상이어야 합니다");
  }

  const existing = db.prepare("SELECT password_hash AS passwordHash FROM users WHERE name = ?").get(cleanName);
  if (existing?.passwordHash) {
    throw new Error("이미 가입된 아이디입니다");
  }

  ensureUser(cleanName);
  const salt = crypto.randomBytes(16).toString("hex");
  const passwordHash = hashPin(cleanPassword, salt);
  db.prepare("UPDATE users SET password_hash = ?, password_salt = ? WHERE name = ?").run(passwordHash, salt, cleanName);
  return cleanName;
}

export function verifyPassword(name, password) {
  const row = db
    .prepare("SELECT password_hash AS passwordHash, password_salt AS passwordSalt FROM users WHERE name = ?")
    .get(name);
  if (!row?.passwordHash || !row?.passwordSalt) return false;
  if (!password) return false;
  const candidate = hashPin(password, row.passwordSalt);
  return safeEqual(candidate, row.passwordHash);
}

export function createSession(name) {
  const token = crypto.randomBytes(32).toString("hex");
  const now = Date.now();
  db.prepare("INSERT INTO sessions (token, user_name, created_at, expires_at) VALUES (?, ?, ?, ?)").run(
    token,
    name,
    new Date(now).toISOString(),
    new Date(now + SESSION_TTL_MS).toISOString()
  );
  return token;
}

export function validateSession(token) {
  const cleanToken = String(token || "").trim();
  if (!cleanToken) return null;

  const row = db
    .prepare("SELECT user_name AS userName, expires_at AS expiresAt FROM sessions WHERE token = ?")
    .get(cleanToken);
  if (!row) return null;

  if (new Date(row.expiresAt).getTime() < Date.now()) {
    db.prepare("DELETE FROM sessions WHERE token = ?").run(cleanToken);
    return null;
  }

  return row.userName;
}

export function deleteSession(token) {
  db.prepare("DELETE FROM sessions WHERE token = ?").run(String(token || "").trim());
}

export function getState(name) {
  const row = db
    .prepare("SELECT messages, items, usage, usage_date AS usageDate FROM user_state WHERE user_name = ?")
    .get(name);

  if (!row) {
    return { messages: [], items: [], usage: 0, usageDate: null };
  }

  return {
    messages: safeParseArray(row.messages),
    items: safeParseArray(row.items),
    usage: Number(row.usage) || 0,
    usageDate: row.usageDate || null,
  };
}

export function saveState(name, state) {
  ensureUser(name);
  const messages = Array.isArray(state?.messages) ? state.messages : [];
  const items = Array.isArray(state?.items) ? state.items : [];
  const usage = Number.isFinite(state?.usage) ? state.usage : 0;
  const usageDate = typeof state?.usageDate === "string" ? state.usageDate : null;

  db.prepare(`
    INSERT INTO user_state (user_name, messages, items, usage, usage_date, updated_at)
    VALUES (@name, @messages, @items, @usage, @usageDate, @updatedAt)
    ON CONFLICT(user_name) DO UPDATE SET
      messages = excluded.messages,
      items = excluded.items,
      usage = excluded.usage,
      usage_date = excluded.usage_date,
      updated_at = excluded.updated_at
  `).run({
    name,
    messages: JSON.stringify(messages),
    items: JSON.stringify(items),
    usage,
    usageDate,
    updatedAt: new Date().toISOString(),
  });
}

export function getSettings(name) {
  const row = db
    .prepare("SELECT model, temperature, max_tokens AS maxTokens FROM user_settings WHERE user_name = ?")
    .get(name);

  if (!row) return { ...DEFAULT_SETTINGS };

  return {
    model: row.model || DEFAULT_SETTINGS.model,
    temperature: Number.isFinite(row.temperature) ? row.temperature : DEFAULT_SETTINGS.temperature,
    maxTokens: Number.isFinite(row.maxTokens) ? row.maxTokens : DEFAULT_SETTINGS.maxTokens,
  };
}

export function saveSettings(name, settings) {
  ensureUser(name);
  const model = String(settings?.model || DEFAULT_SETTINGS.model).trim();
  const temperature = clampNumber(settings?.temperature, 0, 1, DEFAULT_SETTINGS.temperature);
  const maxTokens = clampNumber(settings?.maxTokens, 128, 4096, DEFAULT_SETTINGS.maxTokens);

  db.prepare(`
    INSERT INTO user_settings (user_name, model, temperature, max_tokens, updated_at)
    VALUES (@name, @model, @temperature, @maxTokens, @updatedAt)
    ON CONFLICT(user_name) DO UPDATE SET
      model = excluded.model,
      temperature = excluded.temperature,
      max_tokens = excluded.max_tokens,
      updated_at = excluded.updated_at
  `).run({
    name,
    model,
    temperature,
    maxTokens,
    updatedAt: new Date().toISOString(),
  });

  return { model, temperature, maxTokens };
}

function safeParseArray(text) {
  try {
    const parsed = JSON.parse(text);
    return Array.isArray(parsed) ? parsed : [];
  } catch (_error) {
    return [];
  }
}

function clampNumber(value, min, max, fallback) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, n));
}
