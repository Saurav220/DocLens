# Try DocLens

**No installation needed for the practice round.** Open [demo.html](demo.html) locally, or use **Download raw file** on its GitHub page and open the saved file. Compare a supported answer, an irrelevant quote and a partial list. These examples are fixed. The steps below use the running app.

## Live walkthrough

Use [the local workspace](http://127.0.0.1:3000) after [installation](DEPLOYMENT.md). This walkthrough uses only fictional material and the local model.

## Follow a citation

1. Create an account. Load the optional Alpine field guide and wait until the suggested questions appear.
2. Ask **How long is the Ridge Trail?** The guide says the round trip is 8.4 kilometers and takes about four hours.
3. Select the numbered citation. The preview highlights the sentence in version 1. Keyboard users can focus the number, press Enter to open the preview and Escape to return.
4. Ask **What is the best time to visit it?** The previous subject resolves to the Ridge Trail. The guide recommends June through September.
5. Open **Inspect retrieval** to compare the question, rewritten query, passages and timings. Mark the answer helpful, export Markdown and reopen the saved chat.

![Desktop citation and highlighted source](screenshots/citation.png)

| A follow-up on mobile | The source drawer |
| --- | --- |
| ![Follow-up and answer](screenshots/mobile-chat.png) | ![Exact passage highlighted](screenshots/mobile-citation.png) |

## Control the source

Save this sentence in a local file named `Field schedule.txt`. **The research team meets at 9 am every Friday.**

Open Library, upload it, wait for Ready and choose Ask on that row. Ask **When does the research team meet?** Check that the citation opens Friday in version 1.

![Private library with two indexed files](screenshots/library.png)

Replace the file with **The research team meets on Thursday at 2 pm.** Wait for version 2. A new question uses the replacement, while the older citation still opens Friday. Delete the practice file. The old answer stays in the saved chat, but its citation is unavailable. Update the selection explicitly before asking another question.

Use Temporary for **When does the visitor center open?** with the Alpine guide selected. Leave the temporary chat. The question should be absent from the saved conversation list.

## Compare evidence

To try a disagreement, upload two short text files. Put **The Northside office requires meal receipts within 5 days.** in one and **The Northside office requires meal receipts within 8 days.** in the other. Select both and ask **Do the Northside notices agree on the meal receipt deadline? Give both deadlines.** Inspect both source links. Try **Who is the office director?** Neither sentence identifies the director, so the assistant should decline.

## Inspect the benchmark

Open Evaluation, choose Held out and select the V4 bar. Filter to Misses only. The Beacon Hill extension list illustrates a limitation of a five-passage budget. Four numbers are properly cited and one is missing. Compare the ranks and evidence with [the recorded review](REVIEW.md).

![Retrieval, latency and generation metrics in the development split](screenshots/dashboard.png)

For a repeatable browser run, follow the [test instructions](TESTING.md). The screenshots show disposable accounts with randomly generated example.org addresses.
