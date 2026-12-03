"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  CreditCard,
  Gift,
  IndianRupee,
  KeyRound,
  Loader2,
  QrCode,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Store,
  UserPlus,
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  apiRequest,
  formatINR,
  MembershipConfig,
  setShopToken,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";

declare global {
  interface Window {
    Razorpay?: new (opts: Record<string, unknown>) => { open: () => void };
  }
}

interface RegisterResponse {
  success: boolean;
  message: string;
  shopCode: string;
  shopSlug: string;
  shopName: string;
  mobile: string;
  membershipFeeInr: number;
  durationDays: number;
}

interface UpiIntentResponse {
  success: boolean;
  shopCode: string;
  shopName: string;
  upi: {
    upiUri: string;
    upiId: string;
    qrDataUrl: string;
    amount: string;
  };
}

interface StatusResponse {
  success: boolean;
  shopCode: string;
  shopSlug: string;
  shopName: string;
  expiresAt: string;
  isActive: boolean;
  isFreeTier: boolean;
  latestPayment?: {
    status: string;
    upi_utr?: string;
    payment_method?: string;
    created_at?: string;
    notes?: string;
  } | null;
}

function RegisterInner() {
  const searchParams = useSearchParams();
  const { t, lang } = useI18n();

  const initialMode = searchParams.get("mode");
  const initialTab =
    initialMode === "pay" || initialMode === "redeem"
      ? initialMode
      : "register";
  const initialMobile = searchParams.get("mobile") ?? "";

  const [activeTab, setActiveTab] = useState(initialTab);
  const [config, setConfig] = useState<MembershipConfig | null>(null);

  // Shared shopkeeper credentials across Register -> Pay / Redeem
  const [shopName, setShopName] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [city, setCity] = useState("");
  const [shopUpi, setShopUpi] = useState("");
  const [mobile, setMobile] = useState(initialMobile);
  const [password, setPassword] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [registeredShop, setRegisteredShop] = useState<RegisterResponse | null>(
    null
  );

  // Pay ₹50 state
  const [upiIntent, setUpiIntent] = useState<UpiIntentResponse | null>(null);
  const [upiUtr, setUpiUtr] = useState("");
  const [payNotice, setPayNotice] = useState("");
  const [planStatus, setPlanStatus] = useState<StatusResponse | null>(null);

  // Super Admin free code state
  const [freeCode, setFreeCode] = useState("");
  const [redeemSuccess, setRedeemSuccess] = useState<{
    message: string;
    shopCode: string;
    expiresAt: string;
  } | null>(null);

  useEffect(() => {
    let active = true;
    apiRequest<MembershipConfig>("/api/membership/config")
      .then((res) => {
        if (active) setConfig(res);
      })
      .catch(() => {
        // Fallback config rendered gracefully if offline
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleRegister(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setPayNotice("");
    setRedeemSuccess(null);
    try {
      const res = await apiRequest<RegisterResponse>("/api/register-shop", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          shopName: shopName.trim(),
          ownerName: ownerName.trim(),
          city: city.trim(),
          upiId: shopUpi.trim(),
          mobile: mobile.trim(),
          password,
        }),
      });
      setRegisteredShop(res);
      setActiveTab("pay");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not register shop."
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleCheckStatus() {
    setBusy(true);
    setError("");
    try {
      const res = await apiRequest<StatusResponse>("/api/membership/status", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mobile: mobile.trim(), password }),
      });
      setPlanStatus(res);
    } catch (err) {
      setPlanStatus(null);
      setError(err instanceof Error ? err.message : "Could not verify status.");
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateUpiQr() {
    setBusy(true);
    setError("");
    setPayNotice("");
    try {
      const res = await apiRequest<UpiIntentResponse>(
        "/api/membership/upi-intent",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mobile: mobile.trim(), password }),
        }
      );
      setUpiIntent(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Platform UPI QR unavailable."
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmitUtr(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setPayNotice("");
    try {
      const res = await apiRequest<{ message: string; utr: string }>(
        "/api/membership/upi-submit",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mobile: mobile.trim(),
            password,
            utr: upiUtr.trim(),
          }),
        }
      );
      setPayNotice(res.message);
      setUpiUtr("");
      await handleCheckStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "UTR submission failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRazorpayCheckout() {
    setBusy(true);
    setError("");
    setPayNotice("");
    try {
      const order = await apiRequest<{
        keyId: string;
        orderId: string;
        amountPaise: number;
      }>("/api/membership/pay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mobile: mobile.trim(), password }),
      });
      if (!window.Razorpay) {
        await new Promise<void>((resolve, reject) => {
          const script = document.createElement("script");
          script.src = "https://checkout.razorpay.com/v1/checkout.js";
          script.onload = () => resolve();
          script.onerror = () =>
            reject(new Error("Could not load Razorpay checkout SDK."));
          document.head.appendChild(script);
        });
      }
      if (!window.Razorpay) {
        throw new Error("Razorpay checkout unavailable.");
      }
      new window.Razorpay({
        key: order.keyId,
        order_id: order.orderId,
        amount: order.amountPaise,
        currency: "INR",
        name: "Ankit Roy Print Hub",
        description: "30-day Shop Membership (₹50)",
        prefill: { contact: mobile.trim() },
        handler: () => {
          setPayNotice(
            "Payment submitted! Activation completes automatically once Razorpay capture confirms."
          );
        },
      }).open();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Online checkout failed."
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleRedeemCode(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setRedeemSuccess(null);
    try {
      const res = await apiRequest<{
        message: string;
        token?: string;
        shopCode: string;
        expiresAt: string;
      }>("/api/membership/redeem", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mobile: mobile.trim(),
          password,
          code: freeCode.trim(),
        }),
      });
      if (res.token) {
        setShopToken(res.token);
      }
      setRedeemSuccess({
        message: res.message,
        shopCode: res.shopCode,
        expiresAt: res.expiresAt,
      });
      setFreeCode("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not redeem access code."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Header Pricing Card */}
      <Card className="border-indigo-200 bg-gradient-to-br from-slate-950 via-indigo-950 to-slate-900 text-white shadow-lg">
        <CardHeader className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Badge className="border-indigo-400/30 bg-indigo-500/20 text-indigo-100 hover:bg-indigo-500/25">
              <Sparkles className="mr-1.5 size-3.5" />
              {t("regPlanBadge")}
            </Badge>
            <Badge className="border-emerald-400/30 bg-emerald-500/20 text-emerald-100 hover:bg-emerald-500/20">
              <ShieldCheck className="mr-1.5 size-3.5" />
              Cyberzone Daily Use: Free Active
            </Badge>
          </div>
          <CardTitle className="text-2xl font-bold tracking-tight sm:text-3xl">
            {t("regTitle")}
          </CardTitle>
          <CardDescription className="text-sm text-slate-300">
            {t("regSubtitle")}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="font-semibold text-white">
                {lang === "hi"
                  ? "कस्टमर QR (/p/<दुकान>)"
                  : "Dedicated QR Link (/p/<shop>)"}
              </div>
              <p className="mt-1 text-slate-300">
                {lang === "hi"
                  ? "बिना लॉगिन अपलोड + आपका अपना B&W/Color रेट व UPI QR।"
                  : "No-login upload, server-calculated pricing & direct UPI."}
              </p>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="font-semibold text-white">
                {lang === "hi"
                  ? "विंडोज़ ऑटो प्रिंट एजेंट"
                  : "Silent Windows Print Agent"}
              </div>
              <p className="mt-1 text-slate-300">
                {lang === "hi"
                  ? "ऑटोमैटिक प्रिंटिंग, लाइव प्रिंटर स्टेटस व एक्सेल/PDF रिपोर्ट।"
                  : "Instant WebSocket push, DPAPI security & Excel/PDF exports."}
              </p>
            </div>
            <div className="rounded-xl border border-white/10 bg-white/5 p-3">
              <div className="font-semibold text-white">
                {lang === "hi"
                  ? "सिर्फ ₹50/माह या एडमिन कोड"
                  : "Only ₹50/Month or Free Code"}
              </div>
              <p className="mt-1 text-slate-300">
                {lang === "hi"
                  ? "पेमेंट या सुपर एडमिन फ्री कोड डालते ही प्रिंटिंग चालू।"
                  : "Activate post-registration via ₹50 payment or owner free code."}
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertTitle>Action Required</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {registeredShop && (
        <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100">
          <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
          <AlertTitle>
            Shop Registered — {registeredShop.shopName} (
            <span className="font-mono">{registeredShop.shopCode}</span>)
          </AlertTitle>
          <AlertDescription className="mt-1 text-xs text-emerald-900 dark:text-emerald-200">
            Your customer link{" "}
            <code className="font-mono font-semibold">
              /p/{registeredShop.shopSlug}
            </code>{" "}
            is reserved. Complete <strong>₹50/month activation</strong> below
            or redeem a <strong>Super Admin Free Code</strong> to unlock login
            &amp; printing.
          </AlertDescription>
        </Alert>
      )}

      <Tabs
        value={activeTab}
        onValueChange={(val) => {
          setError("");
          setActiveTab(String(val));
        }}
        className="space-y-4"
      >
        <TabsList className="bg-muted/80">
          <TabsTrigger value="register" className="gap-1.5 text-xs sm:text-sm">
            <UserPlus className="size-3.5" />
            {t("regTabNew")}
          </TabsTrigger>
          <TabsTrigger value="pay" className="gap-1.5 text-xs sm:text-sm">
            <IndianRupee className="size-3.5" />
            {t("regTabPay")}
          </TabsTrigger>
          <TabsTrigger value="redeem" className="gap-1.5 text-xs sm:text-sm">
            <Gift className="size-3.5" />
            {t("regTabCode")}
          </TabsTrigger>
        </TabsList>

        {/* TAB 1: SELF-SERVICE REGISTRATION */}
        <TabsContent value="register">
          <Card className="border-border">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-lg">
                <Store className="size-5 text-primary" />
                Register Your Cybercafe / Xerox Shop
              </CardTitle>
              <CardDescription>
                Create your account first. Printing stays paused until ₹50/mo
                membership is activated or a Super Admin free code is redeemed.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleRegister} className="space-y-4">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="reg-shop-name">Shop / Cybercafe Name</Label>
                    <Input
                      id="reg-shop-name"
                      value={shopName}
                      onChange={(e) => setShopName(e.target.value)}
                      placeholder="Maurya Cybercafe"
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="reg-owner-name">Owner Name</Label>
                    <Input
                      id="reg-owner-name"
                      value={ownerName}
                      onChange={(e) => setOwnerName(e.target.value)}
                      placeholder="Sandeep Kumar"
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="reg-mobile">
                      Shop Mobile Number (10 digits)
                    </Label>
                    <Input
                      id="reg-mobile"
                      inputMode="numeric"
                      pattern="[6-9][0-9]{9}"
                      maxLength={10}
                      value={mobile}
                      onChange={(e) => setMobile(e.target.value)}
                      placeholder="9876543210"
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="reg-password">
                      Password (min 8 characters)
                    </Label>
                    <Input
                      id="reg-password"
                      type="password"
                      minLength={8}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="reg-city">City / Area (optional)</Label>
                    <Input
                      id="reg-city"
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      placeholder="Patna"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="reg-upi">
                      Your Customer Payment UPI ID (optional)
                    </Label>
                    <Input
                      id="reg-upi"
                      value={shopUpi}
                      onChange={(e) => setShopUpi(e.target.value)}
                      placeholder="myshop@okaxis"
                    />
                  </div>
                </div>

                <Button
                  type="submit"
                  disabled={busy}
                  className="h-10 w-full bg-primary font-semibold text-primary-foreground hover:bg-primary/90"
                >
                  {busy ? (
                    <>
                      <Loader2 className="mr-2 size-4 animate-spin" />
                      Registering Shop...
                    </>
                  ) : (
                    "Register Shop & Continue to Activation →"
                  )}
                </Button>
              </form>
            </CardContent>
          </Card>
        </TabsContent>

        {/* TAB 2: PAY ₹50 / RENEW MEMBERSHIP */}
        <TabsContent value="pay" className="space-y-4">
          <Card className="border-border">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-lg">
                <CreditCard className="size-5 text-primary" />
                Activate 30 Days Membership —{" "}
                {formatINR(config?.monthlyFeeInr ?? 50)}
              </CardTitle>
              <CardDescription>
                Verify your registered shop credentials and pay ₹50/month to
                unlock Shopkeeper Dashboard &amp; Print Agent.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="pay-mobile">Registered Shop Mobile</Label>
                  <Input
                    id="pay-mobile"
                    inputMode="numeric"
                    pattern="[6-9][0-9]{9}"
                    maxLength={10}
                    value={mobile}
                    onChange={(e) => setMobile(e.target.value)}
                    placeholder="9876543210"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="pay-password">Shop Password</Label>
                  <Input
                    id="pay-password"
                    type="password"
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy || !mobile || password.length < 8}
                  onClick={() => void handleCheckStatus()}
                >
                  Check Membership Status
                </Button>
              </div>

              {planStatus && (
                <div className="rounded-xl border border-border bg-muted/50 p-3.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <strong>{planStatus.shopName}</strong> (
                      <span className="font-mono">{planStatus.shopCode}</span>)
                    </div>
                    <StatusBadge
                      status={planStatus.isActive ? "ACTIVE" : "PAYMENT_PENDING"}
                    />
                  </div>
                  <p className="mt-1 text-muted-foreground">
                    {planStatus.isFreeTier
                      ? "Free Forever access active."
                      : planStatus.isActive
                        ? `Active until ${planStatus.expiresAt.slice(0, 10)}.`
                        : "Membership payment (₹50) or Super Admin code required."}
                  </p>
                  {planStatus.latestPayment && (
                    <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                      Latest payment: {planStatus.latestPayment.payment_method}{" "}
                      • {planStatus.latestPayment.status}
                      {planStatus.latestPayment.upi_utr
                        ? ` • UTR ${planStatus.latestPayment.upi_utr}`
                        : ""}
                    </p>
                  )}
                </div>
              )}

              {payNotice && (
                <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100">
                  <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
                  <AlertTitle>Submitted</AlertTitle>
                  <AlertDescription>{payNotice}</AlertDescription>
                </Alert>
              )}

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {/* Platform UPI QR Card */}
                <Card className="border-emerald-300/70 bg-emerald-50/40 dark:border-emerald-500/25 dark:bg-emerald-950/20">
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center gap-2 text-base">
                      <QrCode className="size-4 text-emerald-700 dark:text-emerald-400" />
                      Option A: Pay ₹50 via Platform UPI QR
                    </CardTitle>
                    <CardDescription className="text-xs">
                      {config?.upiEnabled
                        ? `Pay ₹50 directly to ${config.platformUpiId} and submit UTR.`
                        : "Available once platform owner sets their UPI ID."}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <Button
                      type="button"
                      disabled={busy || !mobile || password.length < 8}
                      onClick={() => void handleGenerateUpiQr()}
                      className="w-full bg-emerald-700 text-white hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500"
                    >
                      Generate ₹50 UPI QR
                    </Button>

                    {upiIntent && (
                      <div className="space-y-3 rounded-lg bg-background p-3 ring-1 ring-emerald-500/30">
                        <div className="flex flex-col items-center gap-2">
                          <div className="rounded-lg bg-white p-2 shadow-xs">
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={upiIntent.upi.qrDataUrl}
                              alt={`Platform UPI QR ${upiIntent.upi.upiId}`}
                              className="size-40 rounded object-contain"
                            />
                          </div>
                          <div className="font-mono text-xs text-muted-foreground">
                            {upiIntent.upi.upiId} • ₹{upiIntent.upi.amount}
                          </div>
                          <a
                            href={upiIntent.upi.upiUri}
                            className="inline-flex h-8 w-full items-center justify-center rounded-md bg-emerald-600 px-3 text-xs font-semibold text-white hover:bg-emerald-700"
                          >
                            <Smartphone className="mr-1.5 size-3.5" />
                            Pay ₹50 in UPI App
                          </a>
                        </div>

                        <form onSubmit={handleSubmitUtr} className="space-y-2">
                          <Label htmlFor="mem-upi-utr" className="text-xs">
                            Enter 12-Digit UPI UTR / Reference No.
                          </Label>
                          <div className="flex gap-2">
                            <Input
                              id="mem-upi-utr"
                              value={upiUtr}
                              onChange={(e) => setUpiUtr(e.target.value)}
                              placeholder="421987654321"
                              minLength={6}
                              required
                            />
                            <Button type="submit" disabled={busy} size="sm">
                              Submit
                            </Button>
                          </div>
                        </form>
                      </div>
                    )}
                  </CardContent>
                </Card>

                {/* Razorpay Live Checkout Card */}
                <Card className="border-primary/25 bg-indigo-50/40 dark:border-indigo-500/25 dark:bg-indigo-950/25">
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center gap-2 text-base">
                      <CreditCard className="size-4 text-primary" />
                      Option B: Instant Razorpay (₹50/mo)
                    </CardTitle>
                    <CardDescription className="text-xs">
                      {config?.razorpayEnabled
                        ? "Instant automated renewal via UPI, Card, or NetBanking."
                        : "Razorpay Live Checkout awaits live KYC keys — use UPI QR or Super Admin Free Code."}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <Button
                      type="button"
                      disabled={busy || !mobile || password.length < 8}
                      onClick={() => void handleRazorpayCheckout()}
                      className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                    >
                      Pay ₹50 Online via Razorpay
                    </Button>
                    <div className="rounded-lg border border-primary/20 bg-background/80 p-2.5 text-xs text-muted-foreground">
                      Have a <strong>Super Admin Free Code</strong> from Ankit
                      Roy?{" "}
                      <button
                        type="button"
                        onClick={() => setActiveTab("redeem")}
                        className="font-semibold text-primary underline"
                      >
                        Redeem Free Code →
                      </button>
                    </div>
                  </CardContent>
                </Card>
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* TAB 3: REDEEM SUPER ADMIN FREE CODE */}
        <TabsContent value="redeem">
          <Card className="border-border">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-lg">
                <KeyRound className="size-5 text-primary" />
                Redeem Super Admin Free Access Code
              </CardTitle>
              <CardDescription>
                Enter your registered shop credentials and the single-use weekly or
                custom code issued by the Super Admin to unlock free access (1 month free).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {redeemSuccess ? (
                <div className="space-y-4">
                  <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100">
                    <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
                    <AlertTitle>
                      Activated — {redeemSuccess.shopCode}
                    </AlertTitle>
                    <AlertDescription>
                      {redeemSuccess.message}
                    </AlertDescription>
                  </Alert>
                  <Link
                    href="/dashboard/"
                    className="inline-flex h-10 w-full items-center justify-center rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:bg-primary/90"
                  >
                    Open Shopkeeper Dashboard →
                  </Link>
                </div>
              ) : (
                <form onSubmit={handleRedeemCode} className="space-y-4">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="redeem-mobile">Registered Mobile</Label>
                      <Input
                        id="redeem-mobile"
                        inputMode="numeric"
                        pattern="[6-9][0-9]{9}"
                        maxLength={10}
                        value={mobile}
                        onChange={(e) => setMobile(e.target.value)}
                        placeholder="9876543210"
                        required
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="redeem-password">Shop Password</Label>
                      <Input
                        id="redeem-password"
                        type="password"
                        minLength={8}
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        required
                      />
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="redeem-code">Super Admin Free Code</Label>
                    <Input
                      id="redeem-code"
                      value={freeCode}
                      onChange={(e) => setFreeCode(e.target.value)}
                      placeholder="SA-W49-... or FREE-..."
                      minLength={6}
                      required
                    />
                  </div>
                  <Button
                    type="submit"
                    disabled={busy}
                    className="h-10 w-full bg-primary font-semibold text-primary-foreground hover:bg-primary/90"
                  >
                    {busy ? (
                      <>
                        <Loader2 className="mr-2 size-4 animate-spin" />
                        Activating...
                      </>
                    ) : (
                      "Redeem Free Code & Activate Shop"
                    )}
                  </Button>
                </form>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      <div className="text-center text-xs text-muted-foreground">
        Already activated?{" "}
        <Link
          href="/dashboard/"
          className="font-semibold text-primary underline"
        >
          Sign in to Shopkeeper Dashboard
        </Link>
      </div>
    </div>
  );
}

export default function RegisterShopPage() {
  return (
    <Suspense
      fallback={
        <div className="py-12 text-center text-sm text-muted-foreground">
          Loading shop registration...
        </div>
      }
    >
      <RegisterInner />
    </Suspense>
  );
}
