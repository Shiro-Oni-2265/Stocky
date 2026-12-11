export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

let memoryAccessToken: string | null = null;
let refreshPromise: Promise<string | null> | null = null;

if (typeof window !== "undefined") {
  try {
    localStorage.removeItem("stocky_token");
  } catch {
    // Ignore storage unavailability
  }
}

export function getAuthToken(): string | null {
  return memoryAccessToken;
}

export function setAuthToken(token: string | null) {
  memoryAccessToken = token;
  if (typeof window !== "undefined") {
    try {
      localStorage.removeItem("stocky_token");
    } catch {
      // Ignore storage unavailability
    }
  }
}

export async function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        setAuthToken(null);
        return null;
      }
      const body = (await res.json()) as { access_token?: string };
      if (body?.access_token) {
        setAuthToken(body.access_token);
        return body.access_token;
      }
      return null;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

const NON_REFRESH_PATHS = new Set([
  "/auth/login",
  "/auth/register",
  "/auth/demo-login",
  "/auth/refresh",
  "/auth/logout",
]);

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { rawResponse?: boolean } = {}
): Promise<T> {
  const execute = async (tokenOverride?: string | null) => {
    const token = tokenOverride !== undefined ? tokenOverride : getAuthToken();
    const headers = new Headers(options.headers || {});
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    return fetch(`${API_BASE_URL}${path}`, {
      ...options,
      credentials: "include",
      headers,
    });
  };

  let res = await execute();
  if (res.status === 401 && !NON_REFRESH_PATHS.has(path)) {
    const nextToken = await refreshAccessToken();
    if (nextToken) {
      res = await execute(nextToken);
    }
  }

  if (options.rawResponse) {
    if (!res.ok) throw new ApiError(res.status, `HTTP ${res.status}`);
    return res as unknown as T;
  }

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }

  if (!res.ok) {
    const msg =
      typeof data === "object" && data && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    throw new ApiError(res.status, msg, data);
  }
  return data as T;
}
