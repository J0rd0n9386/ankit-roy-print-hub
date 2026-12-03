import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";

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
  title: "Ankit Roy Print Hub",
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
      <body className="min-h-screen overflow-x-hidden bg-background text-foreground selection:bg-primary/20">
        <ThemeProvider>
          <I18nProvider>
            <div className="flex min-h-screen w-full flex-col overflow-x-hidden">
              <Navbar />
              <main className="mx-auto w-full max-w-6xl min-w-0 flex-1 px-4 py-6 sm:py-8">
                {children}
              </main>
              <footer className="border-t border-border/80 bg-card/70 py-5 text-center text-xs text-muted-foreground backdrop-blur-md print:hidden">
                <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-4 sm:flex-row">
                  <span className="font-medium text-foreground/80">
                    Ankit Roy Print Hub • Cloud QR Print SaaS
                  </span>
                  <div className="flex flex-wrap items-center gap-4">
                    <Link
                      href="/"
                      className="transition-colors hover:text-foreground"
                    >
                      Print / Upload
                    </Link>
                    <Link
                      href="/dashboard/"
                      className="transition-colors hover:text-foreground"
                    >
                      Shop Dashboard
                    </Link>
                    <Link
                      href="/register/"
                      className="transition-colors hover:text-foreground"
                    >
                      Shop registration
                    </Link>
                    <Link
                      href="/superadmin/"
                      className="transition-colors hover:text-foreground"
                    >
                      Super Admin
                    </Link>
                  </div>
                </div>
              </footer>
            </div>
          </I18nProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
