/** Talks to the API. The access token lives only in memory; the refresh cookie is invisible to scripts. */

export type Row = Record<string, any>;
export type Paged<T = Row> = { items: T[]; total: number; page: number; page_size: number; pages: number };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

type Params = Record<string, unknown>;
type Options = { method?: string; body?: unknown; params?: Params; form?: FormData; raw?: boolean };

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onSignedOut: () => void = () => {};

export const setSignedOutHandler = (handler: () => void) => void (onSignedOut = handler);
export const hasToken = () => accessToken !== null;
export const setToken = (token: string | null) => void (accessToken = token);

const WEB = { "X-Satrika-Client": "web" };

export function withParams(path: string, params?: Params): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length)) continue;
    query.set(key, Array.isArray(value) ? value.join(",") : String(value));
  }
  const text = query.toString();
  return text ? `${path}${path.includes("?") ? "&" : "?"}${text}` : path;
}

/** Many requests can fail at once when a token expires. They all wait for the same refresh. */
export function refresh(): Promise<boolean> {
  refreshing ??= (async () => {
    try {
      const response = await fetch("/api/v1/auth/refresh", { method: "POST", headers: WEB });
      accessToken = response.ok ? (await response.json()).access_token : null;
      return response.ok;
    } catch {
      return false;
    } finally {
      queueMicrotask(() => (refreshing = null));
    }
  })();
  return refreshing;
}

async function send(path: string, { method = "GET", body, params, form }: Options): Promise<Response> {
  const headers: Record<string, string> = { ...WEB };
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const url = path.startsWith("/api/") ? path : `/api/v1${path}`;
  try {
    return await fetch(withParams(url, params), { method, headers, body: form ?? (body === undefined ? undefined : JSON.stringify(body)) });
  } catch {
    throw new ApiError(0, "offline", "Can't reach Satrika. Check your connection and try again.");
  }
}

async function readError(response: Response): Promise<ApiError> {
  try {
    const { error } = await response.json();
    return new ApiError(response.status, error.code, error.message, error.fields);
  } catch {
    return new ApiError(response.status, "error", response.status === 413 ? "That file is too large." : "Something went wrong. Try again.");
  }
}

export async function request<T = any>(path: string, options: Options = {}): Promise<T> {
  let response = await send(path, options);
  if (response.status === 401 && accessToken) {
    if (await refresh()) response = await send(path, options);
    if (response.status === 401) {
      accessToken = null;
      onSignedOut();
    }
  }
  if (!response.ok) throw await readError(response);
  if (options.raw) return response as T;
  if (response.status === 204) return undefined as T;
  return response.json();
}

export const api = {
  get: <T = any>(path: string, params?: Params) => request<T>(path, { params }),
  post: <T = any>(path: string, body?: unknown, params?: Params) => request<T>(path, { method: "POST", body: body ?? {}, params }),
  put: <T = any>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body: body ?? {} }),
  patch: <T = any>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body: body ?? {} }),
  delete: <T = void>(path: string) => request<T>(path, { method: "DELETE" }),
  upload: <T = any>(path: string, file: File, fields: Record<string, string> = {}, params?: Params) => {
    const form = new FormData();
    for (const [key, value] of Object.entries(fields)) form.set(key, value);
    form.set("file", file);
    return request<T>(path, { method: "POST", form, params });
  },
};

/** Fetches a file with the sign-in header, then opens it in a tab or saves it. */
export async function openFile(path: string, params?: Params, options: Options = {}): Promise<void> {
  // A tab opened after an await is blocked as a pop-up, so it is opened first and filled in later.
  const response = await request<Response>(path, { ...options, params, raw: true });
  const name = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") ?? "")?.[1] ?? "file";
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  if ((response.headers.get("content-disposition") ?? "").startsWith("inline")) {
    link.target = "_blank";
    link.rel = "noopener";
  } else link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Stored files open through a five-minute link, because images and videos can't send a header. */
export async function openStored(fileId: string): Promise<void> {
  const { url } = await api.get<{ url: string }>(`/files/${fileId}/link`);
  const link = document.createElement("a");
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  link.click();
}
