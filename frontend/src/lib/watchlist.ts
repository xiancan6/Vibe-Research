import { api } from "@/lib/api";

const KEY = "vr-watchlist";
const CLOUD_READY_KEY = "vr-watchlist-cloud-ready";

const isCode = (value: unknown): value is string => typeof value === "string" && /^\d{6}$/.test(value);

function normalizeCodes(value: unknown): string[] | null {
  if (!Array.isArray(value) || !value.every(isCode)) return null;
  return Array.from(new Set(value));
}

function writeLocal(codes: string[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(codes));
  } catch {
    /* Keep the current page usable if local storage is unavailable. */
  }
}

function cloudReady(): boolean {
  try {
    return localStorage.getItem(CLOUD_READY_KEY) === "1";
  } catch {
    return false;
  }
}

function markCloudReady() {
  try {
    localStorage.setItem(CLOUD_READY_KEY, "1");
  } catch {
    /* Best effort only. */
  }
}

function syncWatch(codes: string[]) {
  void api.saveUserData("watchlist", codes).then(markCloudReady).catch(() => {});
}

export function loadWatch(): string[] {
  try {
    return normalizeCodes(JSON.parse(localStorage.getItem(KEY) || "[]")) || [];
  } catch {
    return [];
  }
}

export function saveWatch(codes: string[]): string[] {
  const next = normalizeCodes(codes) || [];
  writeLocal(next);
  syncWatch(next);
  return next;
}

export async function loadCloudWatch(): Promise<string[] | null> {
  try {
    const remote = normalizeCodes(await api.userData<unknown>("watchlist"));
    if (remote === null) return null;
    const local = loadWatch();
    if (remote.length > 0 || local.length === 0 || cloudReady()) {
      writeLocal(remote);
      markCloudReady();
      return remote;
    }
    await api.saveUserData("watchlist", local);
    markCloudReady();
  } catch {
    /* Keep the browser cache when the cloud endpoint is unavailable. */
  }
  return null;
}

export function parseCodes(raw: string): string[] {
  const tokens = raw.split(/[^\d]+/).filter(Boolean);
  return Array.from(new Set(tokens.filter((token) => /^\d{6}$/.test(token))));
}

export function addCodes(existing: string[], raw: string): { next: string[]; added: number } {
  const incoming = parseCodes(raw).filter((code) => !existing.includes(code));
  return { next: [...existing, ...incoming], added: incoming.length };
}
