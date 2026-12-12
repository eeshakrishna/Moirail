"use client";

import { MotionConfig } from "motion/react";
import type { ReactNode } from "react";
import { SWRConfig } from "swr";

export function Providers({ children }: { children: ReactNode }) {
  return (
    // reducedMotion="user": Motion drops transform/layout animations when the OS asks it to
    <MotionConfig reducedMotion="user">
      <SWRConfig value={{ revalidateOnFocus: true, errorRetryCount: 2 }}>{children}</SWRConfig>
    </MotionConfig>
  );
}
