import type { Metadata } from "next";
import { RegressionDetailView } from "@/views/RegressionDetailView";

export const metadata: Metadata = { title: "Regression report" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <RegressionDetailView id={id} />;
}
