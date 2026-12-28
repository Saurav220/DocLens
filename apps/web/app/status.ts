export async function readStatus(base: string, request = fetch) {
  async function check(path: string) {
    try {
      const res = await request(new URL("/health/" + path, base), {
        cache: "no-store",
        signal: AbortSignal.timeout(4500),
      });
      // A 503 readiness response still identifies each failing dependency.
      if (res.ok || res.status === 503) return await res.json();
    } catch {
      return null;
    }
  }
  const [api, ready, model] = await Promise.all(
    ["live", "ready", "ollama"].map(check),
  );
  return {
    API: api?.status === "ok",
    PostgreSQL: ready?.postgres === "ok",
    Redis: ready?.redis === "ok",
    Ollama: model?.ollama === "ok",
  };
}
