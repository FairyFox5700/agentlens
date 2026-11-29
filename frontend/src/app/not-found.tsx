import Link from "next/link";

export default function NotFound() {
  return (
    <div className="card p-8 text-center">
      <h1 className="text-lg font-semibold">Page not found</h1>
      <p className="mt-1 text-sm text-slate-600">That route does not exist in AgentLens.</p>
      <Link href="/" className="btn mt-4">
        Back to dashboard
      </Link>
    </div>
  );
}
