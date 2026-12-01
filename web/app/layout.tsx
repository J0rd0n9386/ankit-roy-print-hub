import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import "./globals.css";
import { Navbar } from "@/components/navbar";
import { ThemeProvider } from "@/components/theme-provider";
import { I18nProvider } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const geist = Geist({ subsets: ["latin"], variable: "--font-sans" });

const fontMono = Geist_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
});

export const metadata: Metadata = {
  title: "Ankit Roy Print — Cloud QR Print SaaS",
  description:
    "Scan QR, upload PDFs, pay via UPI QR or counter, and print automatically at cybercafes using Ankit Roy Print.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={cn(
        "antialiased",
        fontMono.variable,
        "font-sans",
        geist.variable
      )}
    >
      <body className="min-h-screen overflow-x-hidden bg-slate-50/70 text-slate-900">
        <ThemeProvider>
          <I18nProvider>
            <div className="flex min-h-screen w-full flex-col overflow-x-hidden">
              <Navbar />
              <main className="mx-auto w-full max-w-6xl min-w-0 flex-1 px-4 py-6 sm:py-8">
                {children}
              </main>
              <footer className="border-t border-slate-200/80 bg-white py-5 text-center text-xs text-slate-500 print:hidden">
                <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-2 px-4 sm:flex-row">
                  <span>
                    Ankit Roy Print SaaS — Invite-only Multi-Tenant Cloud Print
                    Platform
                  </span>
                  <span>
                    Desktop print engine powered by SumatraPDF 3.6.1 (GPLv3)
                  </span>
                </div>
              </footer>
            </div>
          </I18nProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
