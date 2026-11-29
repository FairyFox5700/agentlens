import type { Metadata } from "next";
import { ExperimentsView } from "@/views/ExperimentsView";

export const metadata: Metadata = { title: "Experiments" };

export default function Page() {
  return <ExperimentsView />;
}
