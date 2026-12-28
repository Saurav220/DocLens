import { renderToStaticMarkup } from "react-dom/server";
import * as Tooltip from "@radix-ui/react-tooltip";
import { test, expect } from "vitest";
import { Reply } from "./reply";
import {
  excerpt,
  markdown,
  formattedSize,
  type Message,
  type Ref,
} from "./client";
import { score, missed } from "./dashboard";
import { pending } from "./library";
import type { Source } from "./client";

const reference: Ref = {
  number: 1,
  available: true,
  quote: "Maps are free.",
  document_id: "d",
  version_id: "v",
  filename: "Guide <test>.pdf",
  format: "pdf",
  revision: 3,
  start_offset: 15,
  end_offset: 29,
  page: 2,
};
const answer: Message = {
  id: "a",
  role: "assistant",
  content: "Maps are free. [1]",
  citations: [reference],
  status: "completed",
};
function render(message: Message) {
  return renderToStaticMarkup(
    <Tooltip.Provider>
      <Reply
        message={message}
        preview={() => {}}
        notify={() => {}}
        regenerate={() => {}}
        stage="Searching"
        disabled={false}
      />
    </Tooltip.Provider>,
  );
}

test("saved answers offer source, feedback and developer controls", () => {
  const html = render(answer);
  expect(html).toContain("Open citation 1 in Guide &lt;test&gt;.pdf");
  expect(html).toContain("Inspect retrieval");
  expect(html).toContain("Helpful");
  expect(markdown(answer)).toContain("v3 · p. 2");
});
test("deleted evidence cannot be opened or exported as a live source", () => {
  const stale = { ...answer, citations: [{ ...reference, available: false }] };
  expect(render(stale)).not.toContain("Open citation");
  expect(markdown(stale)).toBe("Maps are free. [1]\n\n[1] Source unavailable");
});
test("temporary replies omit feedback and escape untrusted document markup", () => {
  const html = render({
    ...answer,
    temporary: true,
    content: "<img src=x> [1]",
  });
  expect(html).not.toContain("Helpful");
  expect(html).not.toContain("<img src=x>");
  expect(html).toContain("&lt;img src=x&gt;");
});
test("source positions count code points including non-BMP characters", () => {
  expect(excerpt("🏔 North ☃", 2, 7)).toEqual({
    before: "🏔 ",
    quote: "North",
    after: " ☃",
  });
});
test("export does not turn document text into remote images", () => {
  const output = markdown({
    ...answer,
    content: "<img src=x> ![beacon](https://example.org)",
  });
  expect(output).not.toContain("<img");
  expect(output).not.toContain("](https:");
});
test("unmeasured precision is distinct from zero", () => {
  expect(score("precision", null)).toBe("—");
  expect(score("precision", 0)).toBe("0.0%");
  expect(missed({ scores: { precision: null, correct_refusal: 1 } })).toBe(
    false,
  );
  expect(
    missed({ scores: { precision: null, answer_completeness: 0.5 } }),
  ).toBe(true);
});
test("uploads distinguish in-flight and terminal jobs", () => {
  expect(pending({ status: "embedding" } as Source)).toBe(true);
  expect(pending({ status: "cancelled" } as Source)).toBe(false);
  expect(formattedSize(2 ** 20)).toBe("1.0 MB");
});
