import { Dashboard, Entry, SharedExpense, Trip } from "./types";

type FinanceCache = {
  userId: number;
  month: string;
  dashboard: Dashboard;
  entries: Entry[];
  splits: SharedExpense[];
  borrowings: Entry[];
  trips: Trip[];
};

const CACHE_PREFIX = "kanakku:finance:v2:";
const LEGACY_CACHE_PREFIX = "kanakku:finance:v1:";

function cacheKey(userId: number, month: string) {
  return `${CACHE_PREFIX}${userId}:${month}`;
}

function isFinanceCache(value: unknown, userId: number, month: string): value is FinanceCache {
  if (!value || typeof value !== "object") return false;
  const cache = value as Partial<FinanceCache>;
  return cache.userId === userId
    && cache.month === month
    && Boolean(cache.dashboard && typeof cache.dashboard === "object")
    && Array.isArray(cache.entries)
    && Array.isArray(cache.splits)
    && Array.isArray(cache.borrowings)
    && Array.isArray(cache.trips);
}

export function readFinanceCache(userId: number, month: string): FinanceCache | null {
  try {
    const stored = sessionStorage.getItem(cacheKey(userId, month));
    if (!stored) return null;
    const parsed: unknown = JSON.parse(stored);
    return isFinanceCache(parsed, userId, month) ? parsed : null;
  } catch (error) {
    console.warn("Could not read the local finance cache.", error);
    return null;
  }
}

export function writeFinanceCache(cache: FinanceCache) {
  try {
    sessionStorage.setItem(cacheKey(cache.userId, cache.month), JSON.stringify(cache));
  } catch (error) {
    console.warn("Could not save the local finance cache.", error);
  }
}

export function clearFinanceCache(userId?: number) {
  try {
    const prefixes = userId === undefined
      ? [CACHE_PREFIX, LEGACY_CACHE_PREFIX]
      : [`${CACHE_PREFIX}${userId}:`, `${LEGACY_CACHE_PREFIX}${userId}:`];
    for (let index = sessionStorage.length - 1; index >= 0; index -= 1) {
      const key = sessionStorage.key(index);
      if (key && prefixes.some((prefix) => key.startsWith(prefix))) sessionStorage.removeItem(key);
    }
  } catch (error) {
    console.warn("Could not clear the local finance cache.", error);
  }
}
