export type User = {
  id: string;
  email: string;
  theme: "system" | "light" | "dark";
  inference: "local" | "cloud";
  cloud_available: boolean;
};
export type Source = {
  id: string;
  title: string;
  format: string;
  revision: number;
  status: string;
  progress: number;
  bytes: number;
  active_version_id: string | null;
  latest_version_id: string;
  job_id: string;
  failure_code: string | null;
  created_at: string;
};
export type Chat = {
  id: string;
  title: string;
  document_ids: string[] | null;
  unavailable: boolean;
  last_activity: string;
};
export type Ref = {
  number: number;
  available: boolean;
  quote: string;
  document_id: string;
  version_id: string;
  filename: string;
  format: string;
  revision: number;
  start_offset: number;
  end_offset: number;
  page?: number;
  section?: string;
};
export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: string;
  failure_code?: string;
  citations: Ref[];
  vote?: number;
  temporary?: boolean;
};
export type Version = {
  id: string;
  filename: string;
  status: string;
  revision: number;
  format: string;
  created_at: string;
  bytes: number;
};
export type Upload = {
  document_id: string;
  status: string;
  filename: string;
  reason?: string;
  job_id: string;
};
export type Page<T> = { items: T[]; next_cursor?: string | null };
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}
let csrf = "";
export function setCsrf(value: string) {
  csrf = value;
}
export function describe(error: unknown) {
  return error instanceof Error ? error.message : "Please try again.";
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
): Promise<T> {
  const headers = new Headers();
  if (method !== "GET" && csrf) headers.set("X-CSRF-Token", csrf);
  if (key) headers.set("Idempotency-Key", key);
  if (body !== undefined && !(body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const response = await fetch("/api/v1/" + path, {
    method,
    headers,
    cache: "no-store",
    body:
      body instanceof FormData
        ? body
        : body === undefined
          ? undefined
          : JSON.stringify(body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    if (
      response.status === 401 &&
      !path.startsWith("auth/") &&
      path !== "users/me"
    )
      window.dispatchEvent(new Event("doclens-expired"));
    throw new ApiError(
      data?.error?.message || "Request failed. Check your connection.",
      response.status,
    );
  }
  return response.status === 204
    ? (undefined as T)
    : ((await response.json()) as T);
}
export async function all<T>(path: string): Promise<T[]> {
  const rows: T[] = [];
  let cursor: string | null | undefined;
  do {
    const page: Page<T> = await api<Page<T>>(
      path + (cursor ? "?cursor=" + encodeURIComponent(cursor) : ""),
    );
    rows.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return rows;
}
export function formattedSize(n: number) {
  return n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KB"
      : (n / 1048576).toFixed(1) + " MB";
}
export function markdown(message: Message) {
  const refs = message.citations.map(
    (c) =>
      "[" +
      c.number +
      "] " +
      (c.available
        ? c.filename +
          " · v" +
          c.revision +
          (c.page ? " · p. " + c.page : "") +
          (c.section ? " · " + c.section : "")
        : "Source unavailable"),
  );
  // Preserve reference numbers while keeping uploaded text inert in Markdown viewers.
  return [message.content, ...refs]
    .map((text) =>
      text
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/\]\(/g, "]\\(")
        .replace(/!\[/g, "\\!["),
    )
    .join("\n\n");
}
export function excerpt(text: string, start: number, end: number) {
  let index = 0,
    from = 0,
    to = 0;
  for (const point of text) {
    if (index >= end) break;
    if (index < start) from += point.length;
    to += point.length;
    index++;
  }
  return {
    before: text.slice(0, from),
    quote: text.slice(from, to),
    after: text.slice(to),
  };
}
export const sampleName = "Alpine field guide.md";
export const sampleText = `# Alpine field guide

## Ridge trail

The Ridge Trail starts at Pine Creek and climbs through a forest of mountain hemlock. The round trip is 8.4 kilometers and takes about four hours. The best time to visit is between June and September.

## Visitor center

The Pine Creek visitor center opens at 7 am every day and closes at 6 pm. Paper maps and waterproof packs are available to borrow at the front desk. Return them before closing.

## Wildlife survey

Field observations are recorded at the stone lookout. The August survey identified 28 species of birds, including the golden eagle and Clark's nutcracker.
`;
export const suggestions = [
  "How long is the Ridge Trail?",
  "When does the visitor center open?",
  "Which birds were recorded?",
];
