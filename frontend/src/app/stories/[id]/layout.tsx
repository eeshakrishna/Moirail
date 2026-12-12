import { Suspense } from "react";
import { RetroLoader } from "@/components/ui";
import { StoryShell } from "./StoryShell";

// The story id is only known at request time, and every screen below reads
// it on the client, so the whole section renders inside one Suspense boundary.
export default function StoryLayout({ children }: LayoutProps<"/stories/[id]">) {
  return (
    <Suspense fallback={<RetroLoader label="Opening the case file" />}>
      <StoryShell>{children}</StoryShell>
    </Suspense>
  );
}
