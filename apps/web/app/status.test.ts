import { expect, test } from "vitest";
import { readStatus } from "./status";

test("reports partial readiness independently of model availability", async () => {
  const result = await readStatus("http://api:8000", async (input) => {
    if (String(input).endsWith("/live")) return Response.json({ status: "ok" });
    if (String(input).endsWith("/ready")) {
      return Response.json(
        { postgres: "ok", redis: "unavailable" },
        { status: 503 },
      );
    }
    throw new Error("offline");
  });
  expect(result).toEqual({
    API: true,
    PostgreSQL: true,
    Redis: false,
    Ollama: false,
  });
});
