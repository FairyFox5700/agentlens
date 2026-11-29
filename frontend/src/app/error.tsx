"use client";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div role="alert" className="card border-red-200 p-8">
      <h1 className="text-lg font-semibold text-red-700">Something went wrong</h1>
      <p className="mt-1 text-sm text-slate-700">{error.message}</p>
      <button type="button" className="btn mt-4" onClick={reset}>
        Try again
      </button>
    </div>
  );
}
