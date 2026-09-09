/* One wrapper for every request (BUILD_SPEC §4.5).
 *
 * Confirmed live against this deployment: an unauthenticated /api/* request gets
 * a 302 to authentik.draak.org, NOT a 401. An in-app fetch() follows that
 * redirect and resolves with status 200 and an HTML body -- so `res.ok` is true
 * and JSON.parse then chokes on "<!DOCTYPE html>...". On a home-screen PWA the
 * user has no address bar and no obvious way to recover, so the only safe test
 * is the content type. */

export class SessionExpired extends Error {
  constructor() {
    super("session expired");
    this.name = "SessionExpired";
  }
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    super(`request failed with ${status}`);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { ...init, credentials: "include" });
  const contentType = res.headers.get("content-type") ?? "";

  if (res.redirected || !contentType.includes("application/json")) {
    // A full reload hands the browser to Authentik, which is the only thing
    // that can re-establish the session.
    window.location.href = window.location.href;
    throw new SessionExpired();
  }

  if (!res.ok) {
    throw new ApiError(res.status, await res.json().catch(() => ({})));
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "POST", ...json(body) }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", ...json(body) }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  postText: <T>(path: string, body: string) =>
    request<T>(path, {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body,
    }),
};
