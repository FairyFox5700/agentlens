import type { Metadata } from "next";
import { ComparisonView } from "@/views/ComparisonView";

export const metadata: Metadata = { title: "Experiment comparison" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ComparisonView id={id} />;
}
