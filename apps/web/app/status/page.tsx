import { readStatus } from "../status";

export const dynamic = "force-dynamic";

export default async function Home() {
  const services = await readStatus(
    process.env.API_URL ?? "http://127.0.0.1:8000",
  );
  const ready = services.API && services.PostgreSQL && services.Redis;
  return (
    <main className="mx-auto max-w-2xl px-6 py-14 sm:py-24">
      <header className="flex items-center gap-3 font-semibold text-xl">
        <svg
          aria-hidden="true"
          width="30"
          height="32"
          viewBox="0 0 30 32"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.2"
        >
          <path d="M15 29H3V3h13l7 7v5M15 3v8h8" />
          <circle cx="19" cy="21" r="6" />
          <path d="m23 25 5 5" />
        </svg>
        DocLens
      </header>
      <h1 className="mt-16 text-4xl font-semibold tracking-tight">
        Service status
      </h1>
      <p className="mt-4 mb-9 text-slate-600">
        {ready
          ? "Core services are ready."
          : "Waiting for core services. Check the local setup guide in README.md."}
      </p>
      <dl className="border-t border-slate-300">
        {Object.entries(services).map(([name, online]) => (
          <div
            key={name}
            className="flex justify-between items-center border-b border-slate-200 py-5"
          >
            <dt className="font-medium">
              {name}
              {name === "Ollama" && (
                <span className="text-sm text-slate-500"> · optional</span>
              )}
            </dt>
            <dd className={online ? "text-teal-800" : "text-amber-900"}>
              <span aria-hidden="true">{online ? "● " : "○ "}</span>
              {online ? "Connected" : "Unavailable"}
            </dd>
          </div>
        ))}
      </dl>
      <form method="get">
        <button className="mt-8 cursor-pointer rounded-md bg-teal-900 px-5 py-3 text-sm font-semibold text-white hover:bg-teal-800">
          Check again
        </button>
      </form>
    </main>
  );
}
