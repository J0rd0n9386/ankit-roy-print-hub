"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Languages, Printer, Store, UploadCloud } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function Navbar() {
  const pathname = usePathname();
  const { t, toggleLang } = useI18n();

  const isShopRoute = pathname.startsWith("/dashboard");
  const isCustomerRoute =
    pathname === "/" || pathname.startsWith("/p/");

  const navItems = [
    {
      href: "/",
      label: t("navUpload"),
      icon: UploadCloud,
      active: isCustomerRoute,
    },
    {
      href: "/dashboard/",
      label: t("navDashboard"),
      icon: Store,
      active: isShopRoute,
    },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/80 bg-white/90 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-3">
        <Link
          href="/"
          prefetch={false}
          className="flex items-center gap-2.5 text-slate-900 transition-opacity hover:opacity-85"
        >
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Printer className="size-5" aria-hidden="true" />
          </span>
          <span className="flex flex-col leading-tight">
            <span className="text-sm font-bold tracking-tight sm:text-base">
              {t("brand")}
            </span>
            <span className="text-[11px] font-medium text-slate-500">
              {t("tagline")}
            </span>
          </span>
        </Link>

        <nav
          aria-label="Primary navigation"
          className="flex flex-wrap items-center gap-1.5"
        >
          {navItems.map(({ href, label, icon: Icon, active }) => (
            <Link
              key={href}
              href={href}
              prefetch={false}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors sm:px-3 sm:text-sm",
                active
                  ? "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              )}
            >
              <Icon className="size-3.5 sm:size-4" aria-hidden="true" />
              <span>{label}</span>
            </Link>
          ))}

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={toggleLang}
            aria-label={t("langToggle")}
            className="ml-0.5 gap-1.5 border-slate-300 text-xs font-semibold sm:ml-2"
          >
            <Languages className="size-3.5" aria-hidden="true" />
            <span>{t("langToggle")}</span>
          </Button>
        </nav>
      </div>
    </header>
  );
}
