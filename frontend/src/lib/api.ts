/**
 * API client. Every call is same-origin (/api), so the refresh cookie stays first-party.
 *
 * - The access token lives in memory only (brief §7); the httpOnly refresh cookie renews it.
 * - A 401 from an expired access token triggers one silent refresh (single-flight across
 *   concurrent requests), then the request is retried once.
 * - Network errors and 502/503/504 become `ApiError` with code SERVER_WAKING so screens can
 *   show the "waking up server" state while Render's free tier cold-starts.
 */

import { markServerReady, reportServerWaking } from './serverWake';

export const API_BASE = '/api/v1';

export interface ApiErrorBody {
  error?: { code?: string; message?: string; details?: Record<string, unknown> };
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }

  get isWaking(): boolean {
    return this.code === 'SERVER_WAKING';
  }

  /** Field-level messages from a 422, keyed by the last part of `loc`. */
  fieldErrors(): Record<string, string> {
    const fields = this.details.fields;
    const out: Record<string, string> = {};
    if (Array.isArray(fields)) {
      for (const f of fields as { loc?: string[]; msg?: string }[]) {
        const key = f.loc?.[f.loc.length - 1];
        if (key && f.msg) out[key] = f.msg;
      }
    }
    return out;
  }
}

let accessToken: string | null = null;
let onSessionLost: (() => void) | null = null;
let onTokenRefreshed: ((payload: unknown) => void) | null = null;
let refreshInFlight: Promise<boolean> | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function configureSessionHandlers(handlers: {
  onSessionLost: () => void;
  onTokenRefreshed: (payload: unknown) => void;
}): void {
  onSessionLost = handlers.onSessionLost;
  onTokenRefreshed = handlers.onTokenRefreshed;
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  query?: Query;
  signal?: AbortSignal;
  idempotencyKey?: string;
  /** Don't try a silent refresh on 401 (used by the auth endpoints themselves). */
  noRefresh?: boolean;
  headers?: Record<string, string>;
}

function buildUrl(path: string, query?: Query): string {
  const url = `${API_BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

async function toApiError(response: Response): Promise<ApiError> {
  if ([502, 503, 504].includes(response.status)) {
    // Render cold start / proxy timeout. The readiness probe also returns 503 when the DB sleeps.
    let body: ApiErrorBody = {};
    try {
      body = (await response.json()) as ApiErrorBody;
    } catch {
      // not JSON: proxy page
    }
    if (!body.error?.code) {
      reportServerWaking();
      return new ApiError(response.status, 'SERVER_WAKING', 'The server is waking up.');
    }
  }
  try {
    const body = (await response.json()) as ApiErrorBody;
    return new ApiError(
      response.status,
      body.error?.code ?? 'HTTP_ERROR',
      body.error?.message ?? `Request failed (${String(response.status)})`,
      body.error?.details ?? {},
    );
  } catch {
    return new ApiError(
      response.status,
      'HTTP_ERROR',
      `Request failed (${String(response.status)})`,
    );
  }
}

async function rawFetch(path: string, options: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json', ...options.headers };
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (options.body !== undefined && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey;
  let body: BodyInit | undefined;
  if (options.body instanceof FormData) body = options.body;
  else if (options.body !== undefined) body = JSON.stringify(options.body);
  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body,
      credentials: 'include',
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    reportServerWaking();
    throw new ApiError(0, 'SERVER_WAKING', 'Cannot reach the server.');
  }
  if (![502, 503, 504].includes(response.status)) markServerReady();
  return response;
}

/** Renew the access token from the refresh cookie. Single-flight. Returns success. */
export function refreshSession(): Promise<boolean> {
  refreshInFlight ??= (async () => {
    try {
      for (let attempt = 0; attempt < 2; attempt += 1) {
        const response = await rawFetch('/auth/refresh', { method: 'POST', noRefresh: true });
        if (response.ok) {
          const payload = (await response.json()) as { access_token: string };
          setAccessToken(payload.access_token);
          onTokenRefreshed?.(payload);
          return true;
        }
        const error = await toApiError(response);
        if (error.isWaking) throw error;
        // Another tab rotated the cookie a moment ago: the browser now holds the new one.
        if (error.code === 'REFRESH_RACE' && attempt === 0) continue;
        return false;
      }
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  let response = await rawFetch(path, options);
  if (response.status === 401 && !options.noRefresh && accessToken) {
    const refreshed = await refreshSession();
    if (refreshed) {
      response = await rawFetch(path, options);
    } else {
      setAccessToken(null);
      onSessionLost?.();
    }
  }
  if (!response.ok) throw await toApiError(response);
  if (response.status === 204) return undefined as T;
  const type = response.headers.get('content-type') ?? '';
  if (!type.includes('application/json')) return (await response.blob()) as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) =>
    request<T>(path, { query, signal }),
  post: <T>(path: string, body?: unknown, extra: Omit<RequestOptions, 'method' | 'body'> = {}) =>
    request<T>(path, { ...extra, method: 'POST', body: body ?? {} }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body: body ?? {} }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PATCH', body: body ?? {} }),
  del: <T>(path: string, body?: unknown) => request<T>(path, { method: 'DELETE', body }),
};

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

export interface Page<T> {
  items: T[];
  page: number;
  limit: number;
  total: number;
}
