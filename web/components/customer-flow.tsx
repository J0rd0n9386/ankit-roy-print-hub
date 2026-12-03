"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  CreditCard,
  FileText,
  IndianRupee,
  Loader2,
  Printer,
  QrCode,
  RefreshCw,
  Search,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Store,
  UploadCloud,
} from "lucide-react";

import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Marquee } from "@/components/ui/marquee";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Spotlight } from "@/components/ui/spotlight";
import {
  apiRequest,
  CreateOrderResponse,
  formatINR,
  PaymentMethod,
  PublicOrder,
  PublicShop,
  QuoteResponse,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const MARQUEE_FEATURES = [
  "UPI Direct QR & Deep Link",
  "Duplex (Long / Short Edge)",
  "A3 / A4 / A5 / A6 / A7 / Letter / Legal",
  "Multi-Printer Color Routing",
  "Windows DPAPI Secret Lock",
  "Server-Side Authoritative Pricing",
  "Excel & PDF GST Reports",
  "Invite-Only Tenant Isolation",
];

export function HomeClient({ forcedShopSlug = "" }: { forcedShopSlug?: string }) {
  const searchParams = useSearchParams();
  const pathname = usePathname() ?? "";
  const slugMatch = pathname.match(/^\/p\/([^/]+)/i);
  const pathSlug = slugMatch ? decodeURIComponent(slugMatch[1]) : "";
  const shopParam = (
    forcedShopSlug ||
    pathSlug ||
    searchParams.get("shop") ||
    ""
  ).trim();
  const orderParam = (searchParams.get("order") ?? "").trim().toUpperCase();
  return (
    <HomeClientInner
      key={`${shopParam}|${orderParam}`}
      shopParam={shopParam}
      orderParam={orderParam}
    />
  );
}

function HomeClientInner({
  shopParam,
  orderParam,
}: {
  shopParam: string;
  orderParam: string;
}) {
  const { t, lang } = useI18n();

  const [shopLookupInput, setShopLookupInput] = useState(shopParam || "ARP-1001");
  const [orderLookupInput, setOrderLookupInput] = useState(orderParam);
  const customPagesTimerRef = useRef<number | null>(null);

  const [shop, setShop] = useState<PublicShop | null>(null);
  const [shopLoading, setShopLoading] = useState(() => Boolean(shopParam));
  const [shopError, setShopError] = useState("");

  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [copies, setCopies] = useState(1);
  const [colorMode, setColorMode] = useState("bw");
  const [duplexMode, setDuplexMode] = useState("none");
  const [paperSize, setPaperSize] = useState("A4");
  const [orientation, setOrientation] = useState("portrait");
  const [customPages, setCustomPages] = useState("");

  const [quote, setQuote] = useState<QuoteResponse | null>(null);
  const [quoting, setQuoting] = useState(false);
  const [quoteError, setQuoteError] = useState("");

  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("UPI");

  const [placingOrder, setPlacingOrder] = useState(false);
  const [orderError, setOrderError] = useState("");
  const [createdOrder, setCreatedOrder] = useState<CreateOrderResponse | null>(
    null
  );

  const [utrInput, setUtrInput] = useState("");
  const [submittingUtr, setSubmittingUtr] = useState(false);
  const [utrMessage, setUtrMessage] = useState("");

  const [trackedOrderCode, setTrackedOrderCode] = useState(orderParam);
  const [trackedOrder, setTrackedOrder] = useState<PublicOrder | null>(null);
  const [trackingLoading, setTrackingLoading] = useState(false);
  const [trackingError, setTrackingError] = useState("");

  useEffect(() => {
    if (!shopParam) return;
    let cancelled = false;
    apiRequest<{ success: boolean; shop: PublicShop }>(
      `/api/public/shops/${encodeURIComponent(shopParam)}`
    )
      .then((res) => {
        if (cancelled) return;
        setShop(res.shop);
        setShopError("");
        if (res.shop.upiEnabled) {
          setPaymentMethod("UPI");
        } else if (res.shop.razorpayEnabled) {
          setPaymentMethod("RAZORPAY");
        } else {
          setPaymentMethod("COUNTER");
        }
      })
      .catch((err) => {
        if (cancelled) return;
        setShop(null);
        setShopError(
          err instanceof Error ? err.message : "Failed to load shop."
        );
      })
      .finally(() => {
        if (!cancelled) setShopLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [shopParam]);

  const fetchTrackedOrder = useCallback(async (code: string) => {
    const clean = code.trim().toUpperCase();
    if (!clean) return;
    setTrackingLoading(true);
    setTrackingError("");
    try {
      const res = await apiRequest<{ success: boolean; order: PublicOrder }>(
        `/api/public/orders/${encodeURIComponent(clean)}`
      );
      setTrackedOrder(res.order);
    } catch (err) {
      setTrackedOrder(null);
      setTrackingError(
        err instanceof Error ? err.message : "Order not found."
      );
    } finally {
      setTrackingLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!trackedOrderCode) return;
    let active = true;
    const poll = () => {
      apiRequest<{ success: boolean; order: PublicOrder }>(
        `/api/public/orders/${encodeURIComponent(trackedOrderCode.trim().toUpperCase())}`
      )
        .then((res) => {
          if (!active) return;
          setTrackedOrder(res.order);
          setTrackingError("");
        })
        .catch((err) => {
          if (!active) return;
          setTrackedOrder(null);
          setTrackingError(
            err instanceof Error ? err.message : "Order not found."
          );
        });
    };
    const initialTimer = window.setTimeout(poll, 0);
    const interval = window.setInterval(poll, 5000);
    return () => {
      active = false;
      window.clearTimeout(initialTimer);
      window.clearInterval(interval);
    };
  }, [trackedOrderCode]);

  async function requestQuote(filesToUpload: File[]) {
    if (!shopParam || filesToUpload.length === 0) {
      setQuoteError("Please select at least one PDF or image file.");
      return;
    }
    setQuoting(true);
    setQuoteError("");
    try {
      const form = new FormData();
      filesToUpload.forEach((f) => form.append("files", f));
      form.append("copies", String(Math.max(1, copies)));
      form.append("colorMode", colorMode);
      form.append("duplexMode", duplexMode);
      form.append("paperSize", paperSize);
      form.append("orientation", orientation);
      form.append("customPages", customPages.trim());

      const res = await apiRequest<QuoteResponse>(
        `/api/public/shops/${encodeURIComponent(shopParam)}/quote`,
        { method: "POST", body: form }
      );
      setQuote(res);
    } catch (err) {
      setQuoteError(
        err instanceof Error ? err.message : "Could not calculate quote."
      );
    } finally {
      setQuoting(false);
    }
  }

  async function repriceCurrentTokens(nextOpts?: {
    copies?: number;
    colorMode?: string;
    duplexMode?: string;
    paperSize?: string;
    orientation?: string;
    customPages?: string;
  }) {
    if (!shopParam || !quote?.uploadTokens?.length) return;
    setQuoting(true);
    setQuoteError("");
    try {
      const res = await apiRequest<{
        success: boolean;
        totalPages: number;
        billedPages: number;
        totalAmount: number;
        breakdown?: string;
      }>(`/api/public/shops/${encodeURIComponent(shopParam)}/reprice`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          uploadTokens: quote.uploadTokens,
          copies: nextOpts?.copies ?? copies,
          colorMode: nextOpts?.colorMode ?? colorMode,
          duplexMode: nextOpts?.duplexMode ?? duplexMode,
          paperSize: nextOpts?.paperSize ?? paperSize,
          orientation: nextOpts?.orientation ?? orientation,
          customPages: (nextOpts?.customPages ?? customPages).trim(),
        }),
      });
      setQuote((prev) =>
        prev
          ? {
              ...prev,
              totalPages: res.totalPages,
              billedPages: res.billedPages,
              totalAmount: res.totalAmount,
              breakdown: res.breakdown,
            }
          : prev
      );
    } catch (err) {
      setQuoteError(
        err instanceof Error ? err.message : "Failed to refresh price."
      );
    } finally {
      setQuoting(false);
    }
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(e.target.files ?? []);
    setSelectedFiles(picked);
    setCreatedOrder(null);
    setQuoteError("");
    if (picked.length > 0) {
      void requestQuote(picked);
    } else {
      setQuote(null);
    }
  }

  async function handlePlaceOrder() {
    if (!shopParam || !quote?.uploadTokens?.length) {
      setOrderError("Upload and calculate quote before placing your order.");
      return;
    }
    setPlacingOrder(true);
    setOrderError("");
    setUtrMessage("");
    try {
      const res = await apiRequest<CreateOrderResponse>(
        `/api/public/shops/${encodeURIComponent(shopParam)}/orders`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            uploadTokens: quote.uploadTokens,
            customerName: customerName.trim(),
            customerPhone: customerPhone.trim(),
            paymentMethod,
            copies,
            colorMode,
            duplexMode,
            paperSize,
            orientation,
            customPages: customPages.trim(),
          }),
        }
      );
      setCreatedOrder(res);
      setTrackedOrderCode(res.orderCode);
    } catch (err) {
      setOrderError(
        err instanceof Error ? err.message : "Failed to place print order."
      );
    } finally {
      setPlacingOrder(false);
    }
  }

  async function handleSubmitUtr(e: React.FormEvent) {
    e.preventDefault();
    if (!createdOrder) return;
    setSubmittingUtr(true);
    setOrderError("");
    setUtrMessage("");
    try {
      const res = await apiRequest<{
        success: boolean;
        orderCode: string;
        upiUtr: string;
      }>(
        `/api/public/orders/${encodeURIComponent(createdOrder.orderCode)}/submit-upi`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ utr: utrInput.trim() }),
        }
      );
      setUtrMessage(
        `UTR ${res.upiUtr} submitted for ${res.orderCode}. Shopkeeper verification will start printing immediately.`
      );
      await fetchTrackedOrder(createdOrder.orderCode);
    } catch (err) {
      setOrderError(
        err instanceof Error ? err.message : "Invalid or rejected UTR."
      );
    } finally {
      setSubmittingUtr(false);
    }
  }

  const colorLabels: Record<string, string> = {
    bw: t("colorBw"),
    color: t("colorColor"),
  };
  const duplexLabels: Record<string, string> = {
    none: t("duplexNone"),
    long: t("duplexLong"),
    short: t("duplexShort"),
  };
  const paperLabels: Record<string, string> = {
    A4: "A4",
    A3: "A3",
    A5: "A5",
    A6: "A6",
    A7: "A7",
    Letter: "Letter",
    Legal: "Legal",
  };
  const orientLabels: Record<string, string> = {
    portrait: t("orientPortrait"),
    landscape: t("orientLandscape"),
  };

  return (
    <div className="space-y-8">
      {/* Landing Section */}
      {!shopParam && (
        <>
          <section className="relative overflow-hidden rounded-2xl border border-slate-800 bg-slate-950 px-5 py-10 text-white shadow-xl sm:px-10 sm:py-14">
            <Spotlight
              className="-top-40 left-0 md:-top-20 md:left-60"
              fill="#6366f1"
            />
            <div className="relative z-10 max-w-3xl space-y-5">
              <Badge className="border-indigo-400/30 bg-indigo-500/20 text-indigo-100 hover:bg-indigo-500/25">
                <Sparkles className="mr-1.5 size-3.5" aria-hidden="true" />
                {t("heroBadge")}
              </Badge>
              <h1 className="text-3xl font-bold tracking-tight text-white sm:text-5xl">
                {t("heroTitle")}
              </h1>
              <p className="max-w-2xl text-sm leading-relaxed text-slate-300 sm:text-base">
                {t("heroSubtitle")}
              </p>
              <div className="flex flex-wrap gap-3 pt-1">
                <a
                  href={`/p/${encodeURIComponent((shopLookupInput || "cyberzone").trim())}`}
                  className="inline-flex h-9 items-center justify-center rounded-lg bg-indigo-600 px-4 text-sm font-medium text-white transition hover:bg-indigo-500"
                >
                  <QrCode className="mr-2 size-4" aria-hidden="true" />
                  {t("openShopBtn")}
                </a>
                <Link
                  href="/dashboard/"
                  className="inline-flex h-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-900/70 px-4 text-sm font-medium text-slate-100 transition hover:bg-slate-800"
                >
                  <Store className="mr-2 size-4" aria-hidden="true" />
                  {t("navDashboard")}
                </Link>
                <Link
                  href="/register/"
                  className="inline-flex h-9 items-center justify-center rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-4 text-sm font-medium text-emerald-100 transition hover:bg-emerald-500/25"
                >
                  Register Cybercafe (₹50/mo)
                </Link>
              </div>
            </div>
          </section>

          {/* MagicUI Marquee Strip */}
          <section
            aria-label="Platform capabilities"
            className="relative overflow-hidden rounded-xl border border-border bg-card/80 py-2 shadow-xs backdrop-blur-sm"
          >
            <Marquee pauseOnHover className="[--duration:28s]">
              {MARQUEE_FEATURES.map((feat) => (
                <div
                  key={feat}
                  className="flex items-center gap-2 rounded-full border border-border bg-muted/60 px-3.5 py-1.5 text-xs font-medium text-foreground/85"
                >
                  <ShieldCheck
                    className="size-3.5 text-primary"
                    aria-hidden="true"
                  />
                  <span>{feat}</span>
                </div>
              ))}
            </Marquee>
          </section>

          {/* Quick Actions: Open Shop & Track Order */}
          <section className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Card className="border-border shadow-xs transition-colors hover:border-primary/40">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-lg">
                  <QrCode className="size-5 text-primary" />
                  {t("shopCodePrompt")}
                </CardTitle>
                <CardDescription>
                  {lang === "hi"
                    ? "दुकान के पोस्टर पर लिखा कोड डालें (उदा. ARP-1001)"
                    : "Enter the Cybercafe Shop Code from the desk QR poster (e.g. ARP-1001)"}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const clean = shopLookupInput.trim();
                    if (clean) {
                      window.location.href = `/p/${encodeURIComponent(clean)}`;
                    }
                  }}
                  className="flex flex-col gap-3 sm:flex-row"
                >
                  <div className="flex-1 space-y-1">
                    <Label htmlFor="landing-shop-code" className="sr-only">
                      {t("shopCodeLabel")}
                    </Label>
                    <Input
                      id="landing-shop-code"
                      value={shopLookupInput}
                      onChange={(e) => setShopLookupInput(e.target.value)}
                      placeholder="ARP-1001"
                      required
                    />
                  </div>
                  <Button
                    type="submit"
                    className="bg-primary text-primary-foreground hover:bg-primary/90"
                  >
                    {t("openShopBtn")}
                  </Button>
                </form>
              </CardContent>
            </Card>

            <Card className="border-border shadow-xs transition-colors hover:border-primary/40">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-lg">
                  <Search className="size-5 text-primary" />
                  {t("trackPrompt")}
                </CardTitle>
                <CardDescription>
                  {lang === "hi"
                    ? "अपना ऑर्डर कोड डालकर लाइव प्रिंट स्टेटस देखें"
                    : "Check real-time printing and payment confirmation status"}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const clean = orderLookupInput.trim().toUpperCase();
                    if (clean) setTrackedOrderCode(clean);
                  }}
                  className="flex flex-col gap-3 sm:flex-row"
                >
                  <div className="flex-1 space-y-1">
                    <Label htmlFor="landing-order-code" className="sr-only">
                      Order Code
                    </Label>
                    <Input
                      id="landing-order-code"
                      value={orderLookupInput}
                      onChange={(e) => setOrderLookupInput(e.target.value)}
                      placeholder="ORD-..."
                      required
                    />
                  </div>
                  <Button type="submit" variant="secondary">
                    {t("trackBtn")}
                  </Button>
                </form>
              </CardContent>
            </Card>
          </section>

          {/* How It Works */}
          <section className="space-y-4">
            <h2 className="text-xl font-semibold tracking-tight text-foreground">
              {t("howItWorksTitle")}
            </h2>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {[
                {
                  icon: QrCode,
                  title: t("step1Title"),
                  desc: t("step1Desc"),
                },
                {
                  icon: FileText,
                  title: t("step2Title"),
                  desc: t("step2Desc"),
                },
                {
                  icon: Printer,
                  title: t("step3Title"),
                  desc: t("step3Desc"),
                },
              ].map(({ icon: Icon, title, desc }) => (
                <Card
                  key={title}
                  className="border-border bg-card transition-colors hover:border-primary/40"
                >
                  <CardHeader className="pb-2">
                    <div className="mb-2 flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                      <Icon className="size-5" aria-hidden="true" />
                    </div>
                    <CardTitle className="text-base">{title}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <p className="text-sm text-muted-foreground">{desc}</p>
                  </CardContent>
                </Card>
              ))}
            </div>
          </section>
        </>
      )}

      {/* Active Shop QR Upload Flow */}
      {shopParam && (
        <section className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Link
              href="/"
              prefetch={false}
              className="inline-flex h-8 items-center rounded-lg border border-border bg-card px-3 text-xs font-medium text-foreground transition-colors hover:bg-muted"
            >
              ← {lang === "hi" ? "वापस जाएं" : "Home / Track Order"}
            </Link>
            <Badge variant="outline" className="font-mono text-xs">
              SHOP QR: {shop?.shopCode ?? shopParam}
            </Badge>
          </div>

          {shopLoading && (
            <Card>
              <CardContent className="flex items-center gap-3 py-8 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin text-primary" />
                {lang === "hi"
                  ? "दुकान के रेट और पेमेंट विकल्प लोड हो रहे हैं..."
                  : "Loading cybercafe rates and payment options..."}
              </CardContent>
            </Card>
          )}

          {shopError && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>
                {lang === "hi"
                  ? "दुकान उपलब्ध नहीं है (बंद / एक्सपायर्ड)"
                  : "Shop Unavailable (Offline / Expired)"}
              </AlertTitle>
              <AlertDescription>
                {shopError} —{" "}
                {lang === "hi"
                  ? "इस समय नया प्रिंट ऑर्डर स्वीकार नहीं किया जा सकता।"
                  : "Ordering is currently blocked for this shop."}
              </AlertDescription>
            </Alert>
          )}

          {shop && (
            <>
              <Card className="border-primary/25 bg-gradient-to-br from-indigo-50/70 via-card to-card dark:border-indigo-500/30 dark:from-indigo-950/40 dark:via-card dark:to-card">
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <CardTitle className="text-xl text-foreground sm:text-2xl">
                        {shop.shopName}
                      </CardTitle>
                      <CardDescription className="mt-1">
                        Code: <span className="font-mono">{shop.shopCode}</span>
                        {shop.city ? ` • ${shop.city}` : ""}
                      </CardDescription>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Badge className="bg-primary text-primary-foreground">
                        B&W {formatINR(shop.rateBw)}/pg
                      </Badge>
                      {shop.allowColor !== false && (
                        <Badge variant="secondary" className="border border-border">
                          Color {formatINR(shop.rateColor)}/pg
                        </Badge>
                      )}
                      {shop.allowDuplex !== false && shop.duplexDiscount > 0 && (
                        <Badge variant="outline">
                          Duplex −{formatINR(shop.duplexDiscount)}/pg
                        </Badge>
                      )}
                      {shop.upiEnabled && (
                        <Badge
                          variant="outline"
                          className="border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300"
                        >
                          UPI Direct Ready
                        </Badge>
                      )}
                    </div>
                  </div>
                </CardHeader>
              </Card>

              <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                {/* Left Column: Upload & Options */}
                <Card className="border-border lg:col-span-7">
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-lg">
                      <UploadCloud className="size-5 text-primary" />
                      {t("uploadCardTitle")}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-5">
                    <div className="space-y-2">
                      <Label htmlFor="file-upload-input">
                        {t("selectFilesLabel")}
                      </Label>
                      <div
                        className={cn(
                          "rounded-xl border-2 border-dashed border-border bg-muted/40 p-4 text-center transition hover:border-primary/60"
                        )}
                      >
                        <Input
                          ref={fileInputRef}
                          id="file-upload-input"
                          type="file"
                          multiple
                          accept=".pdf,image/png,image/jpeg,image/webp"
                          onChange={handleFileChange}
                          className="cursor-pointer bg-background"
                        />
                        {selectedFiles.length > 0 && (
                          <ul className="mt-3 space-y-1 text-left text-xs text-muted-foreground">
                            {selectedFiles.map((f) => {
                              const quotedInfo = quote?.files?.find(
                                (qf) => qf.filename === f.name
                              );
                              return (
                                <li
                                  key={`${f.name}-${f.size}`}
                                  className="flex items-center justify-between rounded-md bg-background/85 px-2.5 py-1.5 ring-1 ring-border"
                                >
                                  <span className="truncate pr-2 font-medium text-foreground">
                                    {f.name}
                                  </span>
                                  <span className="shrink-0 font-mono text-muted-foreground">
                                    {quotedInfo
                                      ? `${quotedInfo.pages} pg`
                                      : `${Math.max(1, Math.round(f.size / 1024))} KB`}
                                  </span>
                                </li>
                              );
                            })}
                          </ul>
                        )}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <Label htmlFor="print-copies">{t("copiesLabel")}</Label>
                        <Input
                          id="print-copies"
                          type="number"
                          min={1}
                          max={500}
                          value={copies}
                          onChange={(e) => {
                            const next = Math.max(
                              1,
                              Number(e.target.value) || 1
                            );
                            setCopies(next);
                            if (quote?.uploadTokens?.length) {
                              void repriceCurrentTokens({ copies: next });
                            }
                          }}
                        />
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="print-color">{t("colorLabel")}</Label>
                        <Select
                          value={colorMode}
                          onValueChange={(v) => {
                            if (!v) return;
                            setColorMode(v);
                            if (quote?.uploadTokens?.length) {
                              void repriceCurrentTokens({ colorMode: v });
                            }
                          }}
                        >
                          <SelectTrigger id="print-color" className="w-full">
                            <SelectValue>{colorLabels[colorMode]}</SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="bw">{t("colorBw")}</SelectItem>
                            {shop?.allowColor !== false && (<SelectItem value="color">
                              {t("colorColor")}
                            </SelectItem>)}
                          </SelectContent>
                        </Select>
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="print-duplex">{t("duplexLabel")}</Label>
                        <Select
                          value={duplexMode}
                          onValueChange={(v) => {
                            if (!v) return;
                            setDuplexMode(v);
                            if (quote?.uploadTokens?.length) {
                              void repriceCurrentTokens({ duplexMode: v });
                            }
                          }}
                        >
                          <SelectTrigger id="print-duplex" className="w-full">
                            <SelectValue>
                              {duplexLabels[duplexMode]}
                            </SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="none">
                              {t("duplexNone")}
                            </SelectItem>
                            {shop?.allowDuplex !== false && (<SelectItem value="long">
                              {t("duplexLong")}
                            </SelectItem>)}
                            {shop?.allowDuplex !== false && (<SelectItem value="short">
                              {t("duplexShort")}
                            </SelectItem>)}
                          </SelectContent>
                        </Select>
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="print-paper">{t("paperLabel")}</Label>
                        <Select
                          value={paperSize}
                          onValueChange={(v) => {
                            if (!v) return;
                            setPaperSize(v);
                            if (quote?.uploadTokens?.length) {
                              void repriceCurrentTokens({ paperSize: v });
                            }
                          }}
                        >
                          <SelectTrigger id="print-paper" className="w-full">
                            <SelectValue>{paperLabels[paperSize]}</SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="A4">A4</SelectItem>
                            {shop?.allowA3 !== false && (<SelectItem value="A3">A3</SelectItem>)}
                            {shop?.allowA5 && (<SelectItem value="A5">A5</SelectItem>)}
                            {shop?.allowA6 && (<SelectItem value="A6">A6</SelectItem>)}
                            {shop?.allowA7 && (<SelectItem value="A7">A7</SelectItem>)}
                            {shop?.allowLetter && (<SelectItem value="Letter">Letter</SelectItem>)}
                            {shop?.allowLegal !== false && (<SelectItem value="Legal">Legal</SelectItem>)}
                          </SelectContent>
                        </Select>
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="print-orientation">
                          {t("orientationLabel")}
                        </Label>
                        <Select
                          value={orientation}
                          onValueChange={(v) => {
                            if (!v) return;
                            setOrientation(v);
                            if (quote?.uploadTokens?.length) {
                              void repriceCurrentTokens({ orientation: v });
                            }
                          }}
                        >
                          <SelectTrigger
                            id="print-orientation"
                            className="w-full"
                          >
                            <SelectValue>
                              {orientLabels[orientation]}
                            </SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="portrait">
                              {t("orientPortrait")}
                            </SelectItem>
                            <SelectItem value="landscape">
                              {t("orientLandscape")}
                            </SelectItem>
                          </SelectContent>
                        </Select>
                      </div>

                      <div className="space-y-1.5">
                        <Label htmlFor="print-custom-pages">
                          {t("customPagesLabel")}
                        </Label>
                        <Input
                          id="print-custom-pages"
                          value={customPages}
                          onChange={(e) => {
                            const nextVal = e.target.value;
                            setCustomPages(nextVal);
                            if (customPagesTimerRef.current) {
                              window.clearTimeout(customPagesTimerRef.current);
                            }
                            if (quote?.uploadTokens?.length) {
                              customPagesTimerRef.current = window.setTimeout(
                                () => {
                                  void repriceCurrentTokens({
                                    customPages: nextVal,
                                  });
                                },
                                400
                              );
                            }
                          }}
                          placeholder="e.g. 1-4, 7"
                        />
                      </div>
                    </div>

                    {quoteError && (
                      <Alert variant="destructive">
                        <AlertCircle className="size-4" />
                        <AlertTitle>Quote Error</AlertTitle>
                        <AlertDescription>{quoteError}</AlertDescription>
                      </Alert>
                    )}

                    <Button
                      type="button"
                      variant="secondary"
                      disabled={quoting || selectedFiles.length === 0}
                      onClick={() => {
                        if (quote?.uploadTokens?.length) {
                          void repriceCurrentTokens();
                        } else {
                          void requestQuote(selectedFiles);
                        }
                      }}
                      className="w-full"
                    >
                      {quoting ? (
                        <>
                          <Loader2 className="mr-2 size-4 animate-spin" />
                          Calculating...
                        </>
                      ) : (
                        t("calculateQuoteBtn")
                      )}
                    </Button>
                  </CardContent>
                </Card>

                {/* Right Column: Live Price + Payment */}
                <Card className="border-border lg:col-span-5">
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2 text-lg">
                      <IndianRupee className="size-5 text-primary" />
                      {t("paymentMethodTitle")}
                    </CardTitle>
                    <CardDescription>
                      {lang === "hi"
                        ? "कीमत सर्वर द्वारा सुरक्षित रूप से तय की जाती है"
                        : "Authoritative price computed on server per shop rate"}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-5">
                    {quote ? (
                      <div className="rounded-xl border border-primary/25 bg-primary/8 p-4 dark:bg-primary/15">
                        <div className="flex items-baseline justify-between">
                          <span className="text-sm font-medium text-foreground">
                            Total Payable
                          </span>
                          <span className="text-2xl font-bold text-primary">
                            {formatINR(quote.totalAmount)}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-muted-foreground">
                          {quote.billedPages} billed page(s) × {copies} copy(ies)
                          • {colorLabels[colorMode]} • {paperSize} •{" "}
                          {duplexLabels[duplexMode]}
                        </p>
                      </div>
                    ) : (
                      <div className="rounded-xl border border-dashed border-border bg-muted/40 p-4 text-center text-xs text-muted-foreground">
                        {lang === "hi"
                          ? "लाइव कीमत देखने के लिए PDF या फोटो चुनें"
                          : "Upload files on the left to calculate live print cost."}
                      </div>
                    )}

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <Label htmlFor="cust-name">
                          {t("customerNameLabel")}
                        </Label>
                        <Input
                          id="cust-name"
                          value={customerName}
                          onChange={(e) => setCustomerName(e.target.value)}
                          placeholder="Rahul"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="cust-phone">
                          {t("customerPhoneLabel")}
                        </Label>
                        <Input
                          id="cust-phone"
                          value={customerPhone}
                          onChange={(e) => setCustomerPhone(e.target.value)}
                          placeholder="9876543210"
                        />
                      </div>
                    </div>

                    <div
                      role="radiogroup"
                      aria-label={t("paymentMethodTitle")}
                      className="grid grid-cols-1 gap-2 sm:grid-cols-2"
                    >
                      {shop.upiEnabled && (
                        <button
                          type="button"
                          onClick={() => setPaymentMethod("UPI")}
                          className={cn(
                            "flex items-center gap-2 rounded-lg border px-3 py-2.5 text-left text-sm font-medium transition",
                            paymentMethod === "UPI"
                              ? "border-primary bg-primary/10 text-primary ring-1 ring-primary dark:bg-primary/20 dark:text-indigo-200"
                              : "border-border bg-background text-foreground hover:bg-muted"
                          )}
                        >
                          <Smartphone className="size-4 shrink-0" />
                          <span>{t("payUpi")}</span>
                        </button>
                      )}
                      {shop.counterEnabled && (
                        <button
                          type="button"
                          onClick={() => setPaymentMethod("COUNTER")}
                          className={cn(
                            "flex items-center gap-2 rounded-lg border px-3 py-2.5 text-left text-sm font-medium transition",
                            paymentMethod === "COUNTER"
                              ? "border-primary bg-primary/10 text-primary ring-1 ring-primary dark:bg-primary/20 dark:text-indigo-200"
                              : "border-border bg-background text-foreground hover:bg-muted"
                          )}
                        >
                          <Store className="size-4 shrink-0" />
                          <span>{t("payCounter")}</span>
                        </button>
                      )}
                      {shop.razorpayEnabled && (
                        <button
                          type="button"
                          onClick={() => setPaymentMethod("RAZORPAY")}
                          className={cn(
                            "flex items-center gap-2 rounded-lg border px-3 py-2.5 text-left text-sm font-medium transition sm:col-span-2",
                            paymentMethod === "RAZORPAY"
                              ? "border-primary bg-primary/10 text-primary ring-1 ring-primary dark:bg-primary/20 dark:text-indigo-200"
                              : "border-border bg-background text-foreground hover:bg-muted"
                          )}
                        >
                          <CreditCard className="size-4 shrink-0" />
                          <span>{t("payRazorpay")}</span>
                        </button>
                      )}
                    </div>

                    {orderError && (
                      <Alert variant="destructive">
                        <AlertCircle className="size-4" />
                        <AlertTitle>Order Error</AlertTitle>
                        <AlertDescription>{orderError}</AlertDescription>
                      </Alert>
                    )}

                    <Button
                      type="button"
                      disabled={!quote || placingOrder || quoting}
                      onClick={handlePlaceOrder}
                      className="h-10 w-full bg-primary font-semibold text-primary-foreground hover:bg-primary/90"
                    >
                      {placingOrder ? (
                        <>
                          <Loader2 className="mr-2 size-4 animate-spin" />
                          Creating Order...
                        </>
                      ) : (
                        t("placeOrderBtn")
                      )}
                    </Button>

                    {/* UPI QR & UTR Section */}
                    {createdOrder && createdOrder.paymentMethod === "UPI" && createdOrder.upi && (
                      <div className="space-y-4 rounded-xl border border-emerald-300/70 bg-emerald-50/60 p-4 dark:border-emerald-500/30 dark:bg-emerald-950/25">
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-semibold text-emerald-950 dark:text-emerald-100">
                            Order {createdOrder.orderCode}
                          </span>
                          <Badge className="bg-emerald-700 text-white">
                            {formatINR(createdOrder.upi.amount)}
                          </Badge>
                        </div>
                        <p className="text-xs text-emerald-900 dark:text-emerald-200">
                          {t("upiInstructions")}
                        </p>
                        <div className="flex flex-col items-center gap-3 rounded-lg bg-background p-3 ring-1 ring-emerald-500/30">
                          <div className="rounded-lg bg-white p-2 shadow-xs">
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={createdOrder.upi.qrDataUrl}
                              alt={`UPI QR code for ${createdOrder.upi.upiId}`}
                              className="size-44 rounded-md object-contain"
                            />
                          </div>
                          <div className="text-center text-xs text-muted-foreground">
                            UPI ID:{" "}
                            <span className="font-mono font-semibold text-foreground">
                              {createdOrder.upi.upiId}
                            </span>
                          </div>
                          <a
                            href={createdOrder.upi.upiUri}
                            className="inline-flex h-9 w-full items-center justify-center rounded-lg bg-emerald-600 px-3 text-xs font-semibold text-white hover:bg-emerald-700"
                          >
                            <Smartphone className="mr-1.5 size-3.5" />
                            {t("openUpiApp")}
                          </a>
                        </div>

                        <form onSubmit={handleSubmitUtr} className="space-y-2">
                          <Label htmlFor="upi-utr-input">{t("utrLabel")}</Label>
                          <div className="flex flex-col gap-2 sm:flex-row">
                            <Input
                              id="upi-utr-input"
                              value={utrInput}
                              onChange={(e) => setUtrInput(e.target.value)}
                              placeholder="e.g. 421987654321"
                              minLength={6}
                              required
                              className="bg-background"
                            />
                            <Button
                              type="submit"
                              disabled={submittingUtr}
                              className="bg-emerald-700 text-white hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500"
                            >
                              {submittingUtr ? "Saving..." : t("submitUtrBtn")}
                            </Button>
                          </div>
                        </form>

                        {utrMessage && (
                          <Alert className="border-emerald-300 bg-background text-emerald-900 dark:border-emerald-500/30 dark:text-emerald-100">
                            <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
                            <AlertTitle>UTR Recorded</AlertTitle>
                            <AlertDescription>{utrMessage}</AlertDescription>
                          </Alert>
                        )}
                      </div>
                    )}

                    {createdOrder && createdOrder.paymentMethod === "COUNTER" && (
                      <Alert className="border-amber-300 bg-amber-50 text-amber-950 dark:border-amber-500/30 dark:bg-amber-950/30 dark:text-amber-100">
                        <Clock className="size-4 text-amber-600 dark:text-amber-400" />
                        <AlertTitle>
                          Counter Order {createdOrder.orderCode} Created
                        </AlertTitle>
                        <AlertDescription>
                          Pay {formatINR(createdOrder.totalAmount)} at the shop
                          counter and mention code{" "}
                          <strong className="font-mono">
                            {createdOrder.orderCode}
                          </strong>
                          . Printing starts immediately once verified.
                        </AlertDescription>
                      </Alert>
                    )}

                    {createdOrder &&
                      createdOrder.paymentMethod === "RAZORPAY" &&
                      createdOrder.razorpay && (
                        <Alert className="border-sky-300 bg-sky-50 text-sky-950 dark:border-sky-500/30 dark:bg-sky-950/30 dark:text-sky-100">
                          <CreditCard className="size-4 text-sky-600 dark:text-sky-400" />
                          <AlertTitle>
                            Razorpay Order {createdOrder.orderCode} Ready
                          </AlertTitle>
                          <AlertDescription>
                            Gateway Order ID:{" "}
                            <code className="font-mono">
                              {createdOrder.razorpay.orderId}
                            </code>{" "}
                            ({formatINR(createdOrder.totalAmount)}).
                          </AlertDescription>
                        </Alert>
                      )}
                  </CardContent>
                </Card>
              </div>
            </>
          )}
        </section>
      )}

      {/* Live Order Tracker Card (visible whenever tracking an order) */}
      {trackedOrderCode && (
        <Card className="border-border shadow-xs">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-3">
            <div>
              <CardTitle className="flex items-center gap-2 text-lg">
                <Printer className="size-5 text-primary" />
                {t("orderStatusTitle")}:{" "}
                <span className="font-mono text-primary">
                  {trackedOrderCode}
                </span>
              </CardTitle>
              <CardDescription>
                Auto-refreshing every 5 seconds
              </CardDescription>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void fetchTrackedOrder(trackedOrderCode)}
              disabled={trackingLoading}
            >
              <RefreshCw
                className={cn(
                  "mr-1.5 size-3.5",
                  trackingLoading && "animate-spin"
                )}
              />
              {t("refreshStatusBtn")}
            </Button>
          </CardHeader>
          <CardContent>
            {trackingError && (
              <Alert variant="destructive">
                <AlertCircle className="size-4" />
                <AlertTitle>Tracking Error</AlertTitle>
                <AlertDescription>{trackingError}</AlertDescription>
              </Alert>
            )}
            {trackedOrder && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">Print Status</div>
                    <div className="mt-1">
                      <StatusBadge status={trackedOrder.print_status} />
                    </div>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">Payment</div>
                    <div className="mt-1 flex items-center gap-1.5">
                      <Badge variant="secondary" className="text-[11px]">
                        {trackedOrder.payment_method}
                      </Badge>
                      <StatusBadge status={trackedOrder.payment_status} />
                    </div>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">Options</div>
                    <div className="mt-1 text-xs font-medium text-foreground">
                      {trackedOrder.billed_pages}p × {trackedOrder.copies} •{" "}
                      {trackedOrder.color_mode.toUpperCase()} •{" "}
                      {trackedOrder.paper_size}
                    </div>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">Amount</div>
                    <div className="mt-1 text-sm font-bold text-foreground">
                      {formatINR(trackedOrder.calculated_amount)}
                    </div>
                  </div>
                </div>
                {trackedOrder.hold_reason && (
                  <Alert className="border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-500/30 dark:bg-rose-950/35 dark:text-rose-100">
                    <AlertCircle className="size-4 text-rose-600 dark:text-rose-400" />
                    <AlertTitle>Printer On Hold</AlertTitle>
                    <AlertDescription>
                      {trackedOrder.hold_reason}
                    </AlertDescription>
                  </Alert>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
