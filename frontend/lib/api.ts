import "server-only";

const BASE = process.env.API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

async function call(path: string, init?: RequestInit) {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { cache: "no-store", signal: AbortSignal.timeout(60_000), ...init });
  } catch {
    throw new ApiError(0, `The data service at ${BASE} is not answering.`);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `The data service answered ${res.status}.`;
    throw new ApiError(res.status, detail);
  }
  return res.json();
}

type Args = Record<string, string | number | null | undefined>;

export function get<T>(path: string, args: Args = {}): Promise<T> {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(args)) if (v != null && v !== "") q.set(k, String(v));
  return call(q.size ? `${path}?${q}` : path);
}

/** null when the thing does not exist; any other failure still throws. */
export async function find<T>(path: string): Promise<T | null> {
  try {
    return await get<T>(path);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 422)) return null;
    throw e;
  }
}

export function post<T>(path: string, body: unknown = {}): Promise<T> {
  const key = process.env.API_KEY;
  return call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(key ? { "X-API-Key": key } : {}) },
    body: JSON.stringify(body),
  });
}
