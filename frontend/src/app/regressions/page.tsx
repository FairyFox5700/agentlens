import type { Metadata } from "next";
import { RegressionCenterView } from "@/views/RegressionCenterView";

export const metadata: Metadata = { title: "Regression center" };

export default function Page() {
  return <RegressionCenterView />;
}
