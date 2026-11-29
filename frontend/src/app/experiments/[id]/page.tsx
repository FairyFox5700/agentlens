import type { Metadata } from "next";
import { ExperimentDetailView } from "@/views/ExperimentDetailView";

export const metadata: Metadata = { title: "Experiment" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ExperimentDetailView id={id} />;
}
