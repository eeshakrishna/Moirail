import type { Metadata } from "next";
import { Suspense } from "react";
import { Inter, Press_Start_2P, VT323 } from "next/font/google";
import { Providers } from "@/components/Providers";
import { MobileBar, Sidebar } from "@/components/Sidebar";
import { Starfield } from "@/components/Starfield";
import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin"] });
const pressStart = Press_Start_2P({ variable: "--font-press-start", weight: "400", subsets: ["latin"] });
const vt323 = VT323({ variable: "--font-vt323", weight: "400", subsets: ["latin"] });

export const metadata: Metadata = {
  title: { default: "Moirail", template: "%s · Moirail" },
  description: "The AI that holds the thread of your story world together.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${inter.variable} ${pressStart.variable} ${vt323.variable} antialiased`}>
      <body className="crt">
        <Starfield />
        <Providers>
          <a href="#main" className="pixel sr-only z-50 bg-gold p-3 text-[10px] text-void focus:not-sr-only focus:fixed focus:left-3 focus:top-3">
            Skip to content
          </a>
          <div className="flex min-h-dvh">
            <Suspense fallback={<aside className="panel hidden h-dvh w-64 shrink-0 border-r-2 border-line lg:block" />}>
              <Sidebar />
            </Suspense>
            <div className="flex min-w-0 flex-1 flex-col">
              <MobileBar />
              <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-5 py-8 sm:px-8 lg:py-10">
                {children}
              </main>
            </div>
          </div>
        </Providers>
      </body>
    </html>
  );
}
