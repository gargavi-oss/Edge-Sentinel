/** The only module that talks to the network. */

export class ApiError extends Error {
  constructor(
    message: string,
    /** 0 when the API could not be reached at all. */
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }

  get isUnreachable(): boolean {
    return this.status === 0 || this.status === 502 || this.status === 504;
  }
}

/** A frozen API must become an error; without this, requests wait for ever. */
const GET_TIMEOUT_MS = 10_000;

type Query = Record<string, string | number | undefined>;

export function apiUrl(path: string, query: Query = {}): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, String(value));
  }
  const text = params.toString();
  return `/api${path}${text ? `?${text}` : ""}`;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError("The API is not reachable.", 0);
  }
  if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** Reads both our own error body and FastAPI's validation errors. */
async function errorMessage(response: Response): Promise<string> {
  const body: unknown = await response.json().catch(() => null);
  if (typeof body === "object" && body !== null) {
    if ("error" in body) return (body.error as { message: string }).message;
    if ("detail" in body && Array.isArray(body.detail)) {
      return (body.detail as { loc: (string | number)[]; msg: string }[])
        .map(({ loc, msg }) => `${String(loc.at(-1) ?? "input")}: ${msg}`)
        .join(". ");
    }
  }
  return `The API answered with status ${response.status}.`;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) =>
    request<T>(apiUrl(path, query), {
      signal: AbortSignal.any([AbortSignal.timeout(GET_TIMEOUT_MS), ...(signal ? [signal] : [])]),
    }),
  post: <T>(path: string, body: unknown = {}) =>
    request<T>(apiUrl(path), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  delete: (path: string) => request<undefined>(apiUrl(path), { method: "DELETE" }),
};
