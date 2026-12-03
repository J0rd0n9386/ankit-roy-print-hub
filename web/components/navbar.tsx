"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, UserPlus, Languages, Printer, ShieldCheck, Store, UploadCloud } from "lucide-react";

import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function Navbar() {
  const pathname = usePathname();
  const { t, lang, toggleLang } = useI18n();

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
    { href: "/register/", label: lang === "hi" ? "दुकान पंजीकरण" : "Register shop", icon: UserPlus, active: pathname.startsWith("/register") },
    {
      href: "/superadmin/",
      label: t("navSuperAdmin"),
      icon: ShieldCheck,
      active: pathname.startsWith("/superadmin") || pathname.startsWith("/admin"),
    },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/80 bg-slate-950 backdrop-blur-md print:hidden">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-3">
        <Link
          href="/"
          prefetch={false}
          className="flex items-center gap-2.5 text-white transition-opacity hover:opacity-85"
        >
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Printer className="size-5" aria-hidden="true" />
          </span>
          <span className="flex flex-col leading-tight">
            <span className="text-sm font-bold tracking-tight sm:text-base">
              Ankit Roy Print Hub
            </span>
            <span className="text-[11px] font-medium text-slate-300">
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
                "hidden md:inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors sm:px-3 sm:text-sm",
                active
                  ? "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200"
                  : "text-slate-200 hover:bg-slate-800 hover:text-white"
              )}
            >
              <Icon className="size-3.5 sm:size-4" aria-hidden="true" />
              <span>{label}</span>
            </Link>
          ))}

          <DropdownMenu>
            <DropdownMenuTrigger aria-label={lang === "hi" ? "मेन्यू" : "Navigation menu"} className="rounded-lg p-2 text-white md:hidden"><Menu size={20}/></DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="min-w-48">
              {navItems.map(({href,label,icon:Icon}) => <DropdownMenuItem key={href} render={<a href={href}/>}><Icon/>{label}</DropdownMenuItem>)}
            </DropdownMenuContent>
          </DropdownMenu>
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
