"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Languages,
  Menu,
  Moon,
  Printer,
  ShieldCheck,
  Store,
  Sun,
  UploadCloud,
  UserPlus,
} from "lucide-react";
import { useTheme } from "next-themes";

import { ThemeToggle } from "@/components/theme-provider";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function Navbar() {
  const pathname = usePathname();
  const { t, lang, toggleLang } = useI18n();
  const { resolvedTheme, setTheme } = useTheme();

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
    {
      href: "/register/",
      label: lang === "hi" ? "दुकान पंजीकरण" : "Register shop",
      icon: UserPlus,
      active: pathname.startsWith("/register"),
    },
    {
      href: "/superadmin/",
      label: t("navSuperAdmin"),
      icon: ShieldCheck,
      active: pathname.startsWith("/superadmin") || pathname.startsWith("/admin"),
    },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-border/75 bg-card/85 text-foreground backdrop-blur-xl supports-[backdrop-filter]:bg-card/70 print:hidden">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-3">
        <Link
          href="/"
          prefetch={false}
          className="flex items-center gap-2.5 text-foreground transition-opacity hover:opacity-85"
        >
          <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm ring-1 ring-indigo-400/30">
            <Printer className="size-5" aria-hidden="true" />
          </span>
          <span className="flex flex-col leading-tight">
            <span className="text-sm font-bold tracking-tight sm:text-base">
              Ankit Roy Print Hub
            </span>
            <span className="text-[11px] font-medium text-muted-foreground">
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
                "hidden items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors md:inline-flex sm:px-3 sm:text-sm",
                active
                  ? "bg-primary/12 text-primary ring-1 ring-primary/25 dark:bg-primary/20 dark:text-indigo-300 dark:ring-primary/40"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
              )}
            >
              <Icon className="size-3.5 sm:size-4" aria-hidden="true" />
              <span>{label}</span>
            </Link>
          ))}

          <ThemeToggle />

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={toggleLang}
            aria-label={t("langToggle")}
            className="gap-1.5 border-border/80 bg-background/70 text-xs font-semibold hover:bg-accent"
          >
            <Languages className="size-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">{t("langToggle")}</span>
            <span className="sm:hidden">{lang === "hi" ? "EN" : "हिं"}</span>
          </Button>

          <DropdownMenu>
            <DropdownMenuTrigger
              aria-label={lang === "hi" ? "मेन्यू" : "Navigation menu"}
              render={
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  className="md:hidden"
                />
              }
            >
              <Menu className="size-5" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="min-w-52">
              {navItems.map(({ href, label, icon: Icon }) => (
                <DropdownMenuItem key={href} render={<a href={href} />}>
                  <Icon className="size-4" />
                  <span>{label}</span>
                </DropdownMenuItem>
              ))}
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onClick={() =>
                  setTheme(resolvedTheme === "dark" ? "light" : "dark")
                }
              >
                {resolvedTheme === "dark" ? (
                  <Sun className="size-4 text-amber-500" />
                ) : (
                  <Moon className="size-4 text-indigo-500" />
                )}
                <span>
                  {resolvedTheme === "dark" ? "Switch to Light" : "Switch to Dark"}
                </span>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </nav>
      </div>
    </header>
  );
}
