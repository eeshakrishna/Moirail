import type { Metadata } from "next";
import { NewInvestigation } from "./NewInvestigation";

export const metadata: Metadata = { title: "New investigation" };

export default function NewPage() {
  return <NewInvestigation />;
}
