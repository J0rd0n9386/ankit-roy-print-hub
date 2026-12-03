"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  Copy,
  Gift,
  IndianRupee,
  KeyRound,
  LogOut,
  PlusCircle,
  RefreshCw,
  RotateCcw,
  Share2,
  ShieldCheck,
  Sparkles,
  Store,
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toast } from "@/components/ui/toast";
import {
  AdminMembershipPayment,
  AdminShop,
  apiRequest,
  formatINR,
  FreeShopCodeRow,
  getAdminToken,
  setAdminToken,
  subscribeAuth,
  WeeklyFreeCodeInfo,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const EMPTY_SUB = () => () => {};

interface OverviewStats {
  totalShops: number;
  activeShops: number;
  disabledShops: number;
  totalOrders: number;
  completedOrders: number;
  subscriptionRevenue: number;
  platformPrintVolume: number;
}

interface InviteResult {
  shopCode: string;
  shopName?: string;
  agentToken?: string;
  inviteToken: string;
  setupLink: string;
}

export function SuperAdminPortal() {
  const { t } = useI18n();

  const token = useSyncExternalStore(subscribeAuth, getAdminToken, () => "");
  const hydrated = useSyncExternalStore(EMPTY_SUB, () => true, () => false);

  const [loginId, setLoginId] = useState("");
  const [password, setPassword] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);
  const [loginError, setLoginError] = useState("");
  const [adminIdentity, setAdminIdentity] = useState("");

  const [activeTab, setActiveTab] = useState("shops");
  const [overview, setOverview] = useState<OverviewStats | null>(null);
  const [weeklyCode, setWeeklyCode] = useState<WeeklyFreeCodeInfo | null>(null);
  const [rotatingWeekly, setRotatingWeekly] = useState(false);
  const [shops, setShops] = useState<AdminShop[]>([]);
  const [freeCodes, setFreeCodes] = useState<FreeShopCodeRow[]>([]);
  const [payments, setPayments] = useState<AdminMembershipPayment[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [actionMsg, setActionMsg] = useState("");
  const [inviteOutput, setInviteOutput] = useState<InviteResult | null>(null);
  const [copiedMsg, setCopiedMsg] = useState("");

  // Create cybercafe form
  const [shopName, setShopName] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [ownerMobile, setOwnerMobile] = useState("");
  const [city, setCity] = useState("");
  const [planDays, setPlanDays] = useState("30");
  const [freeForever, setFreeForever] = useState(false);
  const [rateBw, setRateBw] = useState("5");
  const [rateColor, setRateColor] = useState("10");
  const [upiId, setUpiId] = useState("");
  const [creating, setCreating] = useState(false);

  // Manual Super Admin Free Code generator
  const [codeMobile, setCodeMobile] = useState("");
  const [codeGrantDays, setCodeGrantDays] = useState("30");
  const [codeCustom, setCodeCustom] = useState("");
  const [issuingCode, setIssuingCode] = useState(false);
  const [issuedCodeResult, setIssuedCodeResult] = useState<{
    code: string;
    mobile: string;
    grantDays: number;
    expiresAt: string;
  } | null>(null);

  // Platform ₹50 UPI Billing Settings
  const [platformUpiId, setPlatformUpiId] = useState("");
  const [platformUpiName, setPlatformUpiName] = useState("Ankit Roy Print Hub");
  const [savingPlatformUpi, setSavingPlatformUpi] = useState(false);

  const loadData = useCallback(async (authToken: string) => {
    if (!authToken) return;
    setLoading(true);
    setError("");
    try {
      const [meRes, wkRes, ovRes, shRes, codesRes, payRes, psRes] =
        await Promise.all([
          apiRequest<{
            success: boolean;
            user: { email?: string; mobile?: string; name?: string };
          }>("/api/auth/me", { token: authToken }),
          apiRequest<{ success: boolean; weeklyCode: WeeklyFreeCodeInfo }>(
            "/api/admin/weekly-code",
            { token: authToken }
          ),
          apiRequest<{ success: boolean; stats: OverviewStats }>(
            "/api/admin/overview",
            { token: authToken }
          ),
          apiRequest<{ success: boolean; shops: AdminShop[] }>(
            "/api/admin/shops",
            { token: authToken }
          ),
          apiRequest<{ success: boolean; codes: FreeShopCodeRow[] }>(
            "/api/admin/free-shop-codes",
            { token: authToken }
          ),
          apiRequest<{ success: boolean; payments: AdminMembershipPayment[] }>(
            "/api/admin/membership-payments",
            { token: authToken }
          ),
          apiRequest<{
            success: boolean;
            platformUpiId: string;
            platformUpiName: string;
          }>("/api/admin/platform-settings", { token: authToken }),
        ]);
      setAdminIdentity(meRes.user?.email || meRes.user?.mobile || "Super Admin");
      setWeeklyCode(wkRes.weeklyCode ?? null);
      setOverview(ovRes.stats);
      setShops(shRes.shops ?? []);
      setFreeCodes(codesRes.codes ?? []);
      setPayments(payRes.payments ?? []);
      setPlatformUpiId(psRes.platformUpiId ?? "");
      setPlatformUpiName(psRes.platformUpiName ?? "Ankit Roy Print Hub");
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to load admin overview.";
      setError(msg);
      if (
        msg.toLowerCase().includes("401") ||
        msg.toLowerCase().includes("token")
      ) {
        setAdminToken("");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!hydrated || !token) return;
    const timer = window.setTimeout(() => {
      void loadData(token);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [hydrated, token, loadData]);

  async function handleAdminLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoggingIn(true);
    setLoginError("");
    try {
      const cleanId = loginId.trim();
      const res = await apiRequest<{
        success: boolean;
        token: string;
        user?: { email?: string; mobile?: string };
      }>("/api/admin/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          identifier: cleanId,
          email: cleanId,
          phone: cleanId,
          password,
        }),
      });
      setAdminIdentity(res.user?.email || res.user?.mobile || cleanId);
      setAdminToken(res.token);
      setPassword("");
    } catch (err) {
      setLoginError(
        err instanceof Error ? err.message : "Super Admin login failed."
      );
    } finally {
      setLoggingIn(false);
    }
  }

  function handleLogout() {
    setAdminToken("");
    setAdminIdentity("");
    setWeeklyCode(null);
    setShops([]);
    setOverview(null);
  }

  async function handleRotateWeeklyCode() {
    setRotatingWeekly(true);
    setError("");
    setActionMsg("");
    try {
      const res = await apiRequest<{
        success: boolean;
        weeklyCode: WeeklyFreeCodeInfo;
      }>("/api/admin/weekly-code/rotate", {
        method: "POST",
        token,
      });
      setWeeklyCode(res.weeklyCode);
      setActionMsg(
        `Generated fresh weekly Super Admin free code (${res.weeklyCode.code}) valid for 30 days on redeem.`
      );
      await loadData(token);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not rotate weekly Super Admin code."
      );
    } finally {
      setRotatingWeekly(false);
    }
  }

  async function handleCreateShop(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    setError("");
    setInviteOutput(null);
    try {
      const res = await apiRequest<{
        success: boolean;
        shop: { shopCode: string; shopName: string };
        agentToken: string;
        inviteToken: string;
        setupLink: string;
      }>("/api/admin/shops", {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          shopName: shopName.trim(),
          ownerName: ownerName.trim(),
          mobile: ownerMobile.trim(),
          city: city.trim(),
          planDays: freeForever ? 30 : Math.max(0, Number(planDays) || 0),
          freeForever,
          rateBw: Number(rateBw) || 5,
          rateColor: Number(rateColor) || 10,
          upiId: upiId.trim(),
        }),
      });
      setInviteOutput({
        shopCode: res.shop.shopCode,
        shopName: res.shop.shopName,
        agentToken: res.agentToken,
        inviteToken: res.inviteToken,
        setupLink: res.setupLink,
      });
      setShopName("");
      setOwnerName("");
      setOwnerMobile("");
      setCity("");
      setUpiId("");
      setFreeForever(false);
      await loadData(token);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not create cybercafe."
      );
    } finally {
      setCreating(false);
    }
  }

  async function handleToggleStatus(shopId: number, currentStatus: string) {
    const nextStatus = currentStatus === "ACTIVE" ? "OFF" : "ACTIVE";
    try {
      await apiRequest(`/api/admin/shops/${shopId}/status`, {
        method: "PATCH",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      await loadData(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    }
  }

  async function handleRenewShop(shopId: number, grantFree = false) {
    try {
      await apiRequest(`/api/admin/shops/${shopId}/renew`, {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          grantFree ? { days: 30, freeForever: true } : { days: 30 }
        ),
      });
      setActionMsg(
        grantFree
          ? "Granted Free Lifetime Access to shop."
          : "Extended shop membership by 30 days."
      );
      await loadData(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Renew failed.");
    }
  }

  async function handleReissueInvite(shopId: number) {
    try {
      const res = await apiRequest<{
        shopCode: string;
        inviteToken: string;
        setupLink: string;
      }>(`/api/admin/shops/${shopId}/invite`, {
        method: "POST",
        token,
      });
      setInviteOutput({
        shopCode: res.shopCode,
        inviteToken: res.inviteToken,
        setupLink: res.setupLink,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invite failed.");
    }
  }

  async function handleResetMachine(shopId: number) {
    try {
      await apiRequest(`/api/admin/shops/${shopId}/reset-machine`, {
        method: "POST",
        token,
      });
      setActionMsg("PC machine lock cleared.");
      await loadData(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Machine reset failed.");
    }
  }

  async function handleIssueFreeCode(e: React.FormEvent) {
    e.preventDefault();
    setIssuingCode(true);
    setError("");
    setActionMsg("");
    try {
      const res = await apiRequest<{
        code: string;
        mobile: string;
        grantDays: number;
        expiresAt: string;
      }>("/api/admin/free-shop-code", {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mobile: codeMobile.trim(),
          grantDays: Number(codeGrantDays),
          validHours: 168,
          customCode: codeCustom.trim(),
        }),
      });
      setIssuedCodeResult(res);
      setCodeMobile("");
      setCodeCustom("");
      await loadData(token);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not issue free access code."
      );
    } finally {
      setIssuingCode(false);
    }
  }

  async function handleSavePlatformUpi(e: React.FormEvent) {
    e.preventDefault();
    setSavingPlatformUpi(true);
    setError("");
    setActionMsg("");
    try {
      await apiRequest("/api/admin/platform-settings", {
        method: "PUT",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          platformUpiId: platformUpiId.trim(),
          platformUpiName: platformUpiName.trim(),
        }),
      });
      setActionMsg("Platform ₹50 UPI billing settings updated.");
      await loadData(token);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to save platform UPI."
      );
    } finally {
      setSavingPlatformUpi(false);
    }
  }

  async function handleApprovePayment(paymentId: number) {
    setError("");
    setActionMsg("");
    try {
      await apiRequest(`/api/admin/membership-payments/${paymentId}/approve`, {
        method: "POST",
        token,
      });
      setActionMsg("Membership payment approved — shop activated for 30 days!");
      await loadData(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    }
  }

  async function handleRejectPayment(paymentId: number) {
    setError("");
    setActionMsg("");
    try {
      await apiRequest(`/api/admin/membership-payments/${paymentId}/reject`, {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "UTR not matched in bank statement" }),
      });
      setActionMsg("Payment claim marked rejected.");
      await loadData(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rejection failed.");
    }
  }

  function copyValue(label: string, val: string) {
    void navigator.clipboard?.writeText(val);
    setCopiedMsg(`Copied ${label}`);
    toast.add({
      title: `${label} copied`,
      type: "success",
    });
    window.setTimeout(() => setCopiedMsg(""), 2000);
  }

  function copyWeeklyShareMessage() {
    if (!weeklyCode?.code) return;
    const origin =
      typeof window !== "undefined" ? window.location.origin : "";
    const shareText = `Ankit Roy Print Hub — Weekly Super Admin Free Code (${weeklyCode.weekKey}): ${weeklyCode.code}\nRedeem at ${origin}/register/ (Super Admin Code tab) to unlock 1 Month (30 Days) FREE access.`;
    copyValue("Share Message", shareText);
  }

  if (!hydrated) {
    return (
      <div className="py-12 text-center text-sm text-muted-foreground">
        Loading Super Admin Portal...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-md py-8">
        <Card className="border-border shadow-sm">
          <CardHeader>
            <div className="mb-2 flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <ShieldCheck className="size-5" />
            </div>
            <CardTitle className="text-xl">
              {t("superAdminLoginTitle")}
            </CardTitle>
            <CardDescription>
              Daily Super Admin portal. Sign in with your configured Admin Email
              or Mobile Number to view this week&apos;s auto-generated 1-month
              free code, approve cybercafes, and manage billing.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loginError && (
              <Alert variant="destructive" className="mb-4">
                <AlertCircle className="size-4" />
                <AlertTitle>Super Admin Login Failed</AlertTitle>
                <AlertDescription>{loginError}</AlertDescription>
              </Alert>
            )}
            <form onSubmit={handleAdminLogin} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="admin-identifier">
                  {t("emailOrMobileLabel")}
                </Label>
                <Input
                  id="admin-identifier"
                  type="text"
                  inputMode="email"
                  autoComplete="username"
                  value={loginId}
                  onChange={(e) => setLoginId(e.target.value)}
                  placeholder="admin@example.com or 9999999999"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="admin-password">{t("passwordLabel")}</Label>
                <Input
                  id="admin-password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </div>
              <Button
                type="submit"
                disabled={loggingIn}
                className="h-10 w-full bg-primary text-primary-foreground hover:bg-primary/90"
              >
                {loggingIn ? "Signing in..." : t("loginBtn")}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    );
  }

  const pendingPaymentsCount = payments.filter(
    (p) => p.status === "PENDING_VERIFICATION"
  ).length;

  return (
    <div className="min-w-0 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-4 shadow-xs">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <ShieldCheck className="size-5 text-primary" />
            {t("superAdminTitle")}
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            Signed in as{" "}
            <strong className="font-mono text-foreground">
              {adminIdentity || "Super Admin"}
            </strong>{" "}
            • Weekly auto-generated 1-month codes, cybercafe onboarding &amp; ₹50
            billing.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {copiedMsg && (
            <Badge className="bg-emerald-600 text-white">{copiedMsg}</Badge>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={loading}
            onClick={() => void loadData(token)}
          >
            <RefreshCw
              className={cn("mr-1.5 size-3.5", loading && "animate-spin")}
            />
            Refresh
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={handleLogout}
          >
            <LogOut className="mr-1.5 size-3.5" />
            {t("logoutBtn")}
          </Button>
        </div>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertTitle>Super Admin Error</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {actionMsg && (
        <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100">
          <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
          <AlertTitle>Updated</AlertTitle>
          <AlertDescription>{actionMsg}</AlertDescription>
        </Alert>
      )}

      {/* WEEKLY AUTO-GENERATED FREE SUPER ADMIN CODE HERO CARD */}
      {weeklyCode && (
        <Card className="border-primary/25 bg-gradient-to-br from-indigo-50/90 via-card to-card shadow-xs dark:border-indigo-500/30 dark:from-indigo-950/45 dark:via-card dark:to-card">
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-xs">
                  <Sparkles className="size-4" />
                </span>
                <div>
                  <CardTitle className="text-base sm:text-lg">
                    Weekly Auto-Generated Super Admin Free Code
                  </CardTitle>
                  <CardDescription className="text-xs">
                    {weeklyCode.weekLabel} • Automatically rotates every week
                    (IST) • Unlocks{" "}
                    <strong>{weeklyCode.grantDays} days (1 Month Free)</strong>{" "}
                    if redeemed by a shop owner
                  </CardDescription>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge variant="outline" className="font-mono text-xs">
                  <CalendarClock className="mr-1 size-3" />
                  {weeklyCode.weekKey}
                </Badge>
                {weeklyCode.isRedeemed ? (
                  <Badge className="bg-emerald-600 text-white">
                    Redeemed by{" "}
                    {weeklyCode.redeemedShopName ||
                      weeklyCode.redeemedShopCode ||
                      "Shop"}
                  </Badge>
                ) : (
                  <Badge className="bg-primary text-primary-foreground">
                    Active — Ready to Redeem (30d Free)
                  </Badge>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/20 bg-background/90 px-4 py-3">
              <div>
                <div className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
                  This Week&apos;s Super Admin Code (Single-Use)
                </div>
                <div className="mt-0.5 font-mono text-lg font-bold tracking-wider text-primary sm:text-2xl">
                  {weeklyCode.code || weeklyCode.codeHint}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {weeklyCode.code && (
                  <>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        copyValue("Weekly Code", weeklyCode.code)
                      }
                    >
                      <Copy className="mr-1.5 size-3.5" />
                      Copy Code
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={copyWeeklyShareMessage}
                    >
                      <Share2 className="mr-1.5 size-3.5" />
                      Copy Share Text
                    </Button>
                  </>
                )}
                <Button
                  type="button"
                  size="sm"
                  disabled={rotatingWeekly}
                  onClick={() => void handleRotateWeeklyCode()}
                  className="bg-primary text-primary-foreground hover:bg-primary/90"
                >
                  <RefreshCw
                    className={cn(
                      "mr-1.5 size-3.5",
                      rotatingWeekly && "animate-spin"
                    )}
                  />
                  {rotatingWeekly ? "Generating..." : "Generate New Code Now"}
                </Button>
              </div>
            </div>
            <p className="text-[11px] text-muted-foreground">
              Expires automatically on{" "}
              <span className="font-mono">{weeklyCode.expiresAt}</span> when the
              next week starts. Shop owners redeem this on{" "}
              <code className="font-mono">/register/</code> →{" "}
              <strong>3. Super Admin Code</strong> to get 1 month free without
              payment.
            </p>
          </CardContent>
        </Card>
      )}

      {/* Platform KPI Overview */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>Total Cybercafes</CardDescription>
            <CardTitle className="text-2xl font-bold">
              {overview?.totalShops ?? 0}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>Active Shops</CardDescription>
            <CardTitle className="text-2xl font-bold text-emerald-600 dark:text-emerald-400">
              {overview?.activeShops ?? 0}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>Membership Revenue (₹50)</CardDescription>
            <CardTitle className="text-2xl font-bold text-primary">
              {formatINR(overview?.subscriptionRevenue ?? 0)}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>Platform Print Volume</CardDescription>
            <CardTitle className="text-2xl font-bold">
              {formatINR(overview?.platformPrintVolume ?? 0)}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Provisioned Credentials Alert */}
      {inviteOutput && (
        <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100">
          <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
          <AlertTitle className="flex flex-wrap items-center gap-2">
            Invite Ready for {inviteOutput.shopCode}
          </AlertTitle>
          <AlertDescription className="mt-2 space-y-2 text-xs text-emerald-900 dark:text-emerald-100">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-background/90 p-2 ring-1 ring-emerald-500/30">
              <div className="break-all">
                <strong>First-Login Setup Link:</strong>{" "}
                <code className="font-mono">{inviteOutput.setupLink}</code>
              </div>
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => copyValue("Setup Link", inviteOutput.setupLink)}
              >
                <Copy className="mr-1 size-3" />
                Copy Link
              </Button>
            </div>
            {inviteOutput.agentToken && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-background/90 p-2 ring-1 ring-emerald-500/30">
                <div className="break-all">
                  <strong>Windows Agent Token (shown once):</strong>{" "}
                  <code className="font-mono">{inviteOutput.agentToken}</code>
                </div>
                <Button
                  type="button"
                  size="xs"
                  variant="outline"
                  onClick={() =>
                    copyValue("Agent Token", inviteOutput.agentToken!)
                  }
                >
                  <Copy className="mr-1 size-3" />
                  Copy Token
                </Button>
              </div>
            )}
          </AlertDescription>
        </Alert>
      )}

      <Tabs
        value={activeTab}
        onValueChange={(v) => setActiveTab(String(v))}
        className="min-w-0 w-full space-y-4"
      >
        <TabsList className="bg-muted/80">
          <TabsTrigger value="shops" className="gap-1.5 text-xs sm:text-sm">
            <Store className="size-3.5" />
            Shops &amp; Onboarding
          </TabsTrigger>
          <TabsTrigger value="codes" className="gap-1.5 text-xs sm:text-sm">
            <Gift className="size-3.5" />
            Super Admin Free Codes
          </TabsTrigger>
          <TabsTrigger value="billing" className="gap-1.5 text-xs sm:text-sm">
            <IndianRupee className="size-3.5" />
            ₹50 Billing &amp; UPI ({pendingPaymentsCount} pending)
          </TabsTrigger>
        </TabsList>

        {/* TAB 1: SHOPS & PROVISIONING */}
        <TabsContent value="shops" className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="border-border lg:col-span-4">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-lg">
                  <PlusCircle className="size-5 text-primary" />
                  Add Cybercafe
                </CardTitle>
                <CardDescription>
                  Or send shops to <code className="font-mono">/register/</code>{" "}
                  for self-registration (₹50/mo or Weekly Free Code).
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleCreateShop} className="space-y-3">
                  <div className="space-y-1">
                    <Label htmlFor="new-shop-name">Cybercafe Name</Label>
                    <Input
                      id="new-shop-name"
                      value={shopName}
                      onChange={(e) => setShopName(e.target.value)}
                      placeholder="Sharma Cybercafe"
                      required
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="new-owner-name">Shopkeeper Name</Label>
                    <Input
                      id="new-owner-name"
                      value={ownerName}
                      onChange={(e) => setOwnerName(e.target.value)}
                      placeholder="Ramesh Sharma"
                      required
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div className="space-y-1">
                      <Label htmlFor="new-owner-mobile">Mobile</Label>
                      <Input
                        id="new-owner-mobile"
                        value={ownerMobile}
                        onChange={(e) => setOwnerMobile(e.target.value)}
                        placeholder="9876543210"
                        required
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-shop-city">City</Label>
                      <Input
                        id="new-shop-city"
                        value={city}
                        onChange={(e) => setCity(e.target.value)}
                        placeholder="Patna"
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-3 gap-2">
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-days">Plan Days</Label>
                      <Input
                        id="new-plan-days"
                        type="number"
                        min="0"
                        max="3650"
                        disabled={freeForever}
                        value={planDays}
                        onChange={(e) => setPlanDays(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-rate-bw">B&amp;W ₹</Label>
                      <Input
                        id="new-rate-bw"
                        type="number"
                        step="0.5"
                        value={rateBw}
                        onChange={(e) => setRateBw(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-rate-color">Color ₹</Label>
                      <Input
                        id="new-rate-color"
                        type="number"
                        step="0.5"
                        value={rateColor}
                        onChange={(e) => setRateColor(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="flex items-center justify-between rounded-lg border border-border bg-muted/50 px-3 py-2 text-xs">
                    <Label htmlFor="new-free-forever">
                      Grant Free Forever Access
                    </Label>
                    <Switch
                      id="new-free-forever"
                      checked={freeForever}
                      onCheckedChange={(checked) => setFreeForever(checked)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="new-shop-upi">
                      Initial UPI VPA (optional)
                    </Label>
                    <Input
                      id="new-shop-upi"
                      value={upiId}
                      onChange={(e) => setUpiId(e.target.value)}
                      placeholder="shop@upi"
                    />
                  </div>
                  <Button
                    type="submit"
                    disabled={creating}
                    className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                  >
                    {creating
                      ? "Provisioning..."
                      : "Create Shop & Generate Invite"}
                  </Button>
                </form>
              </CardContent>
            </Card>

            <Card className="min-w-0 border-border lg:col-span-8">
              <CardHeader>
                <CardTitle className="text-lg">Registered Cybercafes</CardTitle>
                <CardDescription>
                  Manage activation, +30d / Free Forever grants, machine locks,
                  and invites.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {shops.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border py-8 text-center text-sm text-muted-foreground">
                    No shops registered yet.
                  </div>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Shop</TableHead>
                        <TableHead>Rates &amp; UPI</TableHead>
                        <TableHead>Status &amp; Plan</TableHead>
                        <TableHead>Machine Lock</TableHead>
                        <TableHead className="text-right">Controls</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {shops.map((s) => {
                        const isFree =
                          String(s.expires_at ?? "").startsWith("9999") ||
                          s.shop_code === "ARP-7823";
                        return (
                          <TableRow key={s.id}>
                            <TableCell className="align-top text-xs">
                              <div className="font-semibold text-foreground">
                                {s.shop_name}
                              </div>
                              <div className="font-mono text-primary">
                                {s.shop_code}
                              </div>
                              <div className="text-muted-foreground">
                                {s.owner_name} • {s.mobile}
                              </div>
                            </TableCell>
                            <TableCell className="align-top text-xs">
                              <div>
                                B&amp;W ₹{s.rate_bw} • Color ₹{s.rate_color}
                              </div>
                              <div className="font-mono text-[11px] text-muted-foreground">
                                {s.upi_id || "No UPI"}
                              </div>
                              <div className="text-muted-foreground">
                                {s.order_count ?? 0} orders (
                                {formatINR(s.earnings ?? 0)})
                              </div>
                            </TableCell>
                            <TableCell className="align-top text-xs">
                              <StatusBadge status={s.status} />
                              <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                                {isFree
                                  ? "FREE FOREVER"
                                  : `Exp: ${s.expires_at?.slice(0, 10) ?? "—"}`}
                              </div>
                            </TableCell>
                            <TableCell className="align-top font-mono text-[11px] text-muted-foreground">
                              {s.machine_id || "Unbound"}
                            </TableCell>
                            <TableCell className="align-top text-right">
                              <div className="flex flex-wrap justify-end gap-1.5">
                                <Button
                                  type="button"
                                  size="xs"
                                  variant={
                                    s.status === "ACTIVE"
                                      ? "outline"
                                      : "default"
                                  }
                                  onClick={() =>
                                    void handleToggleStatus(s.id, s.status)
                                  }
                                >
                                  {s.status === "ACTIVE" ? "Disable" : "Enable"}
                                </Button>
                                <Button
                                  type="button"
                                  size="xs"
                                  variant="secondary"
                                  onClick={() =>
                                    void handleRenewShop(s.id, false)
                                  }
                                >
                                  +30d
                                </Button>
                                {!isFree && (
                                  <Button
                                    type="button"
                                    size="xs"
                                    variant="outline"
                                    onClick={() =>
                                      void handleRenewShop(s.id, true)
                                    }
                                  >
                                    Free Forever
                                  </Button>
                                )}
                                <Button
                                  type="button"
                                  size="xs"
                                  variant="outline"
                                  onClick={() =>
                                    void handleReissueInvite(s.id)
                                  }
                                >
                                  <KeyRound className="mr-1 size-3" />
                                  Invite
                                </Button>
                                {s.machine_id && (
                                  <Button
                                    type="button"
                                    size="xs"
                                    variant="outline"
                                    onClick={() =>
                                      void handleResetMachine(s.id)
                                    }
                                  >
                                    <RotateCcw className="mr-1 size-3" />
                                    Unlock PC
                                  </Button>
                                )}
                              </div>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {/* TAB 2: SUPER ADMIN FREE ACCESS CODES */}
        <TabsContent value="codes" className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="border-border lg:col-span-5">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-lg">
                  <Gift className="size-5 text-primary" />
                  Issue Extra Super Admin Code
                </CardTitle>
                <CardDescription>
                  Create an additional single-use code (in addition to the
                  weekly auto-generated 30-day code above). Leave mobile empty
                  to let any registered shopkeeper redeem once.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <form onSubmit={handleIssueFreeCode} className="space-y-3">
                  <div className="space-y-1">
                    <Label htmlFor="code-mobile">
                      Lock to Shop Mobile (optional)
                    </Label>
                    <Input
                      id="code-mobile"
                      inputMode="numeric"
                      maxLength={10}
                      value={codeMobile}
                      onChange={(e) => setCodeMobile(e.target.value)}
                      placeholder="Leave empty for any shop"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="code-grant">Free Access Duration</Label>
                    <Select
                      value={codeGrantDays}
                      onValueChange={(v) => {
                        if (v) setCodeGrantDays(v);
                      }}
                    >
                      <SelectTrigger id="code-grant" className="w-full">
                        <SelectValue>
                          {codeGrantDays === "0"
                            ? "Free Forever"
                            : `${codeGrantDays} Days Free`}
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="30">
                          30 Days Free (1 Month)
                        </SelectItem>
                        <SelectItem value="90">90 Days Free</SelectItem>
                        <SelectItem value="0">Free Forever</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="code-custom">
                      Custom Code (optional, min 8 chars)
                    </Label>
                    <Input
                      id="code-custom"
                      value={codeCustom}
                      onChange={(e) => setCodeCustom(e.target.value)}
                      placeholder="Auto-generate secure code if blank"
                    />
                  </div>
                  <Button
                    type="submit"
                    disabled={issuingCode}
                    className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                  >
                    {issuingCode ? "Generating..." : "Generate Free Code"}
                  </Button>
                </form>

                {issuedCodeResult && (
                  <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100">
                    <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
                    <AlertTitle>One-Time Free Code Generated</AlertTitle>
                    <AlertDescription className="mt-2 space-y-2 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded bg-background/90 p-2 ring-1 ring-emerald-500/30">
                        <code className="font-mono font-bold break-all">
                          {issuedCodeResult.code}
                        </code>
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          onClick={() =>
                            copyValue("Free Code", issuedCodeResult.code)
                          }
                        >
                          <Copy className="mr-1 size-3" />
                          Copy
                        </Button>
                      </div>
                      <p className="text-emerald-800 dark:text-emerald-200">
                        Target:{" "}
                        {issuedCodeResult.mobile || "Any registered shop"} •
                        Duration:{" "}
                        {issuedCodeResult.grantDays === 0
                          ? "Free Forever"
                          : `${issuedCodeResult.grantDays} days`}
                      </p>
                    </AlertDescription>
                  </Alert>
                )}
              </CardContent>
            </Card>

            <Card className="min-w-0 border-border lg:col-span-7">
              <CardHeader>
                <CardTitle className="text-lg">
                  Super Admin Free Codes Ledger
                </CardTitle>
                <CardDescription>
                  Includes automated weekly 30-day codes and custom codes;
                  redeemed codes cannot be reused.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {freeCodes.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border py-8 text-center text-xs text-muted-foreground">
                    No free access codes issued yet.
                  </div>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Type</TableHead>
                        <TableHead>Code</TableHead>
                        <TableHead>Target</TableHead>
                        <TableHead>Grant</TableHead>
                        <TableHead>Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {freeCodes.map((c) => (
                        <TableRow key={c.digest}>
                          <TableCell className="text-xs">
                            {c.is_auto_weekly ? (
                              <Badge variant="secondary" className="text-[10px]">
                                Weekly {c.week_key || "Auto"}
                              </Badge>
                            ) : (
                              <Badge variant="outline" className="text-[10px]">
                                Manual
                              </Badge>
                            )}
                          </TableCell>
                          <TableCell className="font-mono text-xs">
                            <div className="flex items-center gap-1.5">
                              <span>
                                {c.code ||
                                  c.code_hint ||
                                  `${c.digest.slice(0, 8)}...`}
                              </span>
                              {c.code && !c.redeemed_at && (
                                <Button
                                  type="button"
                                  size="xs"
                                  variant="ghost"
                                  onClick={() => copyValue("Code", c.code!)}
                                  aria-label="Copy code"
                                >
                                  <Copy className="size-3" />
                                </Button>
                              )}
                            </div>
                          </TableCell>
                          <TableCell className="font-mono text-xs">
                            {c.mobile || "Any shop"}
                          </TableCell>
                          <TableCell className="text-xs">
                            {c.grant_days === 0
                              ? "Forever"
                              : `${c.grant_days}d`}
                          </TableCell>
                          <TableCell className="text-xs">
                            {c.redeemed_at ? (
                              <span className="text-emerald-600 dark:text-emerald-400">
                                Redeemed{" "}
                                {c.redeemed_shop_name
                                  ? `by ${c.redeemed_shop_name}`
                                  : ""}
                              </span>
                            ) : (
                              <Badge variant="outline">Unused</Badge>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        {/* TAB 3: ₹50 MEMBERSHIP & PLATFORM UPI */}
        <TabsContent value="billing" className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="border-border lg:col-span-4">
              <CardHeader>
                <CardTitle className="text-lg">
                  Platform Owner UPI Settings (₹50/mo)
                </CardTitle>
                <CardDescription>
                  Configure your UPI ID so new cybercafes can scan &amp; pay ₹50
                  from `/register/`.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleSavePlatformUpi} className="space-y-3">
                  <div className="space-y-1">
                    <Label htmlFor="plat-upi-id">Platform UPI ID (VPA)</Label>
                    <Input
                      id="plat-upi-id"
                      value={platformUpiId}
                      onChange={(e) => setPlatformUpiId(e.target.value)}
                      placeholder="ankitroy@okaxis"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="plat-upi-name">Payee Display Name</Label>
                    <Input
                      id="plat-upi-name"
                      value={platformUpiName}
                      onChange={(e) => setPlatformUpiName(e.target.value)}
                      placeholder="Ankit Roy Print Hub"
                    />
                  </div>
                  <Button
                    type="submit"
                    disabled={savingPlatformUpi}
                    className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                  >
                    {savingPlatformUpi
                      ? "Saving..."
                      : "Save Platform UPI Settings"}
                  </Button>
                </form>
              </CardContent>
            </Card>

            <Card className="min-w-0 border-border lg:col-span-8">
              <CardHeader>
                <CardTitle className="text-lg">
                  ₹50 Membership Payments &amp; Verification Queue
                </CardTitle>
                <CardDescription>
                  Approve ₹50 UPI UTR submissions to unlock 30 days for newly
                  registered shops. Razorpay payments auto-activate on capture.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {payments.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border py-8 text-center text-xs text-muted-foreground">
                    No membership payments submitted yet.
                  </div>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Shop</TableHead>
                        <TableHead>Method &amp; UTR</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead className="text-right">Action</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {payments.map((p) => (
                        <TableRow key={p.id}>
                          <TableCell className="text-xs">
                            <div className="font-semibold">{p.shop_name}</div>
                            <div className="font-mono text-muted-foreground">
                              {p.shop_code} • {p.mobile}
                            </div>
                          </TableCell>
                          <TableCell className="text-xs">
                            <div>
                              <strong>{formatINR(p.amount)}</strong> •{" "}
                              {p.payment_method}
                            </div>
                            {p.upi_utr && (
                              <div className="font-mono text-[11px] text-primary">
                                UTR: {p.upi_utr}
                              </div>
                            )}
                          </TableCell>
                          <TableCell>
                            <StatusBadge status={p.status} />
                          </TableCell>
                          <TableCell className="text-right">
                            {p.status === "PENDING_VERIFICATION" ? (
                              <div className="flex flex-wrap justify-end gap-1.5">
                                <Button
                                  type="button"
                                  size="xs"
                                  className="bg-emerald-600 text-white hover:bg-emerald-700"
                                  onClick={() =>
                                    void handleApprovePayment(p.id)
                                  }
                                >
                                  Verify &amp; +30d
                                </Button>
                                <Button
                                  type="button"
                                  size="xs"
                                  variant="outline"
                                  onClick={() => void handleRejectPayment(p.id)}
                                >
                                  Reject
                                </Button>
                              </div>
                            ) : (
                              <span className="font-mono text-[11px] text-muted-foreground">
                                {p.verified_at?.slice(0, 10) || "—"}
                              </span>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
