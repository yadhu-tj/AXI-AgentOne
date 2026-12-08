let token = null;
let refreshFlight = null;
let generation = 0;

async function request(path, { body, headers, ...options } = {}) {
  const result = await fetch(path, {
    ...options,
    credentials: "same-origin",
    headers: {
      ...(token && { Authorization: `Bearer ${token}` }),
      ...(body !== undefined && { "Content-Type": body instanceof Blob ? body.type : "application/json" }),
      ...headers,
    },
    body: body instanceof Blob || body === undefined ? body : JSON.stringify(body),
  });
  if (!result.ok) {
    const payload = await result.json().catch(() => null);
    const error = new Error(payload?.error?.message || `Request failed (HTTP ${result.status}).`);
    error.status = result.status;
    error.code = payload?.error?.code;
    error.details = payload?.error?.details;
    throw error;
  }
  if (result.status === 204) return null;
  return result.headers.get("content-type")?.includes("application/json")
    ? result.json() : result.blob();
}

export function refresh() {
  if (!refreshFlight) {
    const current = generation;
    const hadToken = Boolean(token);
    refreshFlight = request("/api/auth/refresh", { method: "POST" }).then((data) => {
      if (current !== generation) throw new Error("The session has changed.");
      token = data.access_token;
    }).catch((error) => {
      if (error.status === 401 && hadToken) {
        token = null;
        window.dispatchEvent(new Event("axi-session-expired"));
      }
      throw error;
    }).finally(() => { refreshFlight = null; });
  }
  return refreshFlight;
}

export async function api(path, options) {
  try {
    return await request(path, options);
  } catch (error) {
    if (error.status !== 401 || options?.signal?.aborted) throw error;
    await refresh();
    return request(path, options);
  }
}

export async function signIn(body) {
  generation += 1;
  const result = await request("/api/auth/login", { method: "POST", body });
  token = result.access_token;
  return request("/api/auth/me");
}

export async function restore() {
  await refresh();
  return request("/api/auth/me");
}

export async function signOut() {
  // Let an in-flight refresh settle so it can't put a rotated cookie back after logout.
  if (refreshFlight) await refreshFlight.catch(() => {});
  generation += 1;
  await request("/api/auth/logout", { method: "POST" });
  token = null;
}

export const post = (path, body, options) => api(path, { ...options, method: "POST", body });
export const put = (path, body) => api(path, { method: "PUT", body });
export const query = (params) => new URLSearchParams(Object.entries(params).filter(([, value]) => value != null && value !== "")).toString();

export async function listAll(path, signal, filters = {}) {
  const limit = 100;
  const rows = [];
  for (let offset = 0; ; offset += limit) {
    const page = await api(`${path}?${query({ ...filters, limit, offset })}`, { signal });
    rows.push(...page);
    if (page.length < limit) return rows;
  }
}
