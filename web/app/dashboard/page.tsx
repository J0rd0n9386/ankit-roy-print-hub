"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  Copy,
  Download,
  FileSpreadsheet,
  FileText,
  IndianRupee,
  Loader2,
  LogOut,
  Printer,
  QrCode,
  RefreshCw,
  RotateCcw,
  Settings,
  Store,
  Trash2,
  UserPlus,
  Users,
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
  apiRequest,
  apiUrl,
  downloadProtectedFile,
  formatINR,
  getShopToken,
  RateAuditEntry,
  ReportSummary,
  setShopToken,
  ShopOrder,
  ShopProfile,
  ShopQrPoster,
  StaffMember,
  subscribeAuth,
} from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const EMPTY_SUB = () => () => {};

function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function ShopDashboardPage() {
  const { t } = useI18n();

  const token = useSyncExternalStore(subscribeAuth, getShopToken, () => "");
  const hydrated = useSyncExternalStore(EMPTY_SUB, () => true, () => false);

  const [loginMobile, setLoginMobile] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState("");

  const [userRole, setUserRole] = useState("SHOPKEEPER");
  const [userName, setUserName] = useState("");
  const [shop, setShop] = useState<ShopProfile | null>(null);
  const [rateAudits, setRateAudits] = useState<RateAuditEntry[]>([]);
  const [orders, setOrders] = useState<ShopOrder[]>([]);
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [qrPoster, setQrPoster] = useState<ShopQrPoster | null>(null);
  const [historySearch, setHistorySearch] = useState("");
  const [daysUntilExpiry, setDaysUntilExpiry] = useState<number | null>(null);
  const [isAgentStale, setIsAgentStale] = useState(false);

  const [loadingDash, setLoadingDash] = useState(false);
  const [dashError, setDashError] = useState("");
  const [actionMsg, setActionMsg] = useState("");

  const [activeTab, setActiveTab] = useState("queue");
  const [setup, setSetup] = useState(false);
  const [agentDownloadUrl, setAgentDownloadUrl] = useState("/downloads/Ankit_Roy_Print_Agent.zip");
  const [pairKey, setPairKey] = useState("");
  const [pairBusy, setPairBusy] = useState(false);
  const [connectMessage, setConnectMessage] = useState("");
  useEffect(() => {
    let active = true;
    apiRequest<{ downloadUrl?: string }>("/api/agent/version")
      .then((res) => {
        if (active && res.downloadUrl?.trim()) {
          setAgentDownloadUrl(res.downloadUrl.trim());
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);
  useEffect(() => {
    if (!token) return;
    let active = true;
    const timer = window.setInterval(async () => {
      try {
        const data = await apiRequest<{shop: ShopProfile}>("/api/shop/me", { token });
        if (active) {
          setShop(data.shop);
          setIsAgentStale(
            Boolean(
              data.shop.agent_last_seen &&
                Date.now() - Date.parse(data.shop.agent_last_seen) > 120000
            )
          );
        }
      } catch { if (active) setConnectMessage("Could not refresh printer status. Check your connection."); }
    }, 15000);
    return () => { active = false; window.clearInterval(timer); };
  }, [token]);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [searchQuery, setSearchQuery] = useState("");

  // Settings form
  const [options, setOptions] = useState({
    allowColor: true, allowDuplex: true, allowA3: true, allowA5: false,
    allowA6: false, allowA7: false, allowLetter: false, allowLegal: true,
  });
  const [rateBw, setRateBw] = useState("5");
  const [rateColor, setRateColor] = useState("10");
  const [duplexDiscount, setDuplexDiscount] = useState("0");
  const [a3Multiplier, setA3Multiplier] = useState("2");
  const [upiId, setUpiId] = useState("");
  const [upiDisplayName, setUpiDisplayName] = useState("");
  const [savingSettings, setSavingSettings] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [changingPassword, setChangingPassword] = useState(false);

  // Reports
  const [fromDate, setFromDate] = useState(todayIsoDate);
  const [toDate, setToDate] = useState(todayIsoDate);
  const [reportSummary, setReportSummary] = useState<ReportSummary | null>(
    null
  );
  const [reportOrders, setReportOrders] = useState<ShopOrder[]>([]);
  const [loadingReport, setLoadingReport] = useState(false);
  const [exportingFmt, setExportingFmt] = useState("");

  // Staff creation
  const [staffName, setStaffName] = useState("");
  const [staffMobile, setStaffMobile] = useState("");
  const [staffPassword, setStaffPassword] = useState("");
  const [addingStaff, setAddingStaff] = useState(false);

  const loadOrders = useCallback(
    async (authToken: string, filterVal: string, qVal: string) => {
      const qs = new URLSearchParams();
      if (filterVal && filterVal !== "ALL") {
        qs.set("status_filter", filterVal);
      }
      if (qVal.trim()) {
        qs.set("q", qVal.trim());
      }
      const res = await apiRequest<{ success: boolean; orders: ShopOrder[] }>(
        `/api/shop/orders?${qs.toString()}`,
        { token: authToken }
      );
      setOrders(res.orders);
    },
    []
  );

  const loadReport = useCallback(
    async (authToken: string, start: string, end: string) => {
      setLoadingReport(true);
      try {
        const res = await apiRequest<{
          success: boolean;
          summary: ReportSummary;
          orders: ShopOrder[];
        }>(
          `/api/shop/reports?fromDate=${encodeURIComponent(start)}&toDate=${encodeURIComponent(end)}`,
          { token: authToken }
        );
        setReportSummary(res.summary);
        setReportOrders(res.orders);
      } finally {
        setLoadingReport(false);
      }
    },
    []
  );

  const loadAll = useCallback(
    async (
      authToken: string,
      filterVal = "ALL",
      qVal = "",
      startDate = todayIsoDate(),
      endDate = todayIsoDate()
    ) => {
      if (!authToken) return;
      setLoadingDash(true);
      setDashError("");
      try {
        const me = await apiRequest<{
          success: boolean;
          user: { name: string; role: string };
          shop: ShopProfile;
          rateAuditLogs: RateAuditEntry[];
        }>("/api/shop/me", { token: authToken });
        setUserRole(me.user.role);
        setUserName(me.user.name);
        setShop(me.shop);
        setIsAgentStale(
          Boolean(
            me.shop.agent_last_seen &&
              Date.now() - Date.parse(me.shop.agent_last_seen) > 120000
          )
        );
        if (me.shop.expires_at) {
          const expMs = Date.parse(me.shop.expires_at);
          setDaysUntilExpiry(
            Number.isNaN(expMs)
              ? null
              : Math.ceil((expMs - Date.now()) / (1000 * 60 * 60 * 24))
          );
        } else {
          setDaysUntilExpiry(null);
        }
        setRateAudits(me.rateAuditLogs ?? []);
        setOptions({
          allowColor: me.shop.allow_color !== 0,
          allowDuplex: me.shop.allow_duplex !== 0,
          allowA3: me.shop.allow_a3 !== 0,
          allowA5: me.shop.allow_a5 !== 0,
          allowA6: me.shop.allow_a6 !== 0,
          allowA7: me.shop.allow_a7 !== 0,
          allowLetter: me.shop.allow_letter !== 0,
          allowLegal: me.shop.allow_legal !== 0,
        });
        setRateBw(String(me.shop.rate_bw));
        setRateColor(String(me.shop.rate_color));
        setDuplexDiscount(String(me.shop.duplex_discount ?? 0));
        setA3Multiplier(String(me.shop.a3_multiplier ?? 2));
        setUpiId(me.shop.upi_id ?? "");
        setUpiDisplayName(me.shop.upi_display_name ?? me.shop.shop_name);

        await loadOrders(authToken, filterVal, qVal);
        await loadReport(authToken, startDate, endDate);

        const posterRes = await apiRequest<ShopQrPoster>("/api/shop/qr-poster", {
          token: authToken,
        });
        setQrPoster(posterRes);

        if (me.user.role === "SHOPKEEPER") {
          const st = await apiRequest<{
            success: boolean;
            staff: StaffMember[];
          }>("/api/shop/staff", { token: authToken });
          setStaff(st.staff ?? []);
        }
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Session expired or invalid.";
        setDashError(msg);
        if (
          msg.toLowerCase().includes("401") ||
          msg.toLowerCase().includes("token") ||
          msg.toLowerCase().includes("membership")
        ) {
          setShopToken("");
        }
      } finally {
        setLoadingDash(false);
      }
    },
    [loadOrders, loadReport]
  );

  useEffect(() => {
    if (!hydrated || !token) return;
    const timer = window.setTimeout(() => {
      void loadAll(token);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [hydrated, token, loadAll]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginLoading(true);
    setLoginError("");
    try {
      const res = await apiRequest<{ success: boolean; token: string }>(
        "/api/shop/login",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            phone: loginMobile.trim(),
            password: loginPassword,
          }),
        }
      );
      setShopToken(res.token);
      setLoginPassword("");
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setLoginLoading(false);
    }
  }

  function handleLogout() {
    setPairKey("");
    setSetup(false);
    setConnectMessage("");
    setShopToken("");
    setShop(null);
    setOrders([]);
  }

  async function handleVerifyPayment(orderId: number) {
    setActionMsg("");
    setDashError("");
    try {
      const res = await apiRequest<{ orderCode: string }>(
        `/api/shop/orders/${orderId}/confirm-payment`,
        { method: "POST", token }
      );
      setActionMsg(
        `Payment verified for ${res.orderCode}. Queued for automatic print.`
      );
      await loadOrders(token, statusFilter, searchQuery);
    } catch (err) {
      setDashError(
        err instanceof Error ? err.message : "Failed to verify payment."
      );
    }
  }

  async function handleUpdateOrderStatus(orderId: number, status: string) {
    setActionMsg("");
    setDashError("");
    try {
      await apiRequest(`/api/shop/orders/${orderId}/status`, {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      setActionMsg(`Order #${orderId} updated to ${status}.`);
      await loadOrders(token, statusFilter, searchQuery);
    } catch (err) {
      setDashError(
        err instanceof Error ? err.message : "Failed to update order status."
      );
    }
  }

  async function handleSaveSettings(e: React.FormEvent) {
    e.preventDefault();
    setSavingSettings(true);
    setDashError("");
    setActionMsg("");
    try {
      await apiRequest("/api/shop/settings", {
        method: "PUT",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...options,
          rateBw: Number(rateBw),
          rateColor: Number(rateColor),
          duplexDiscount: Number(duplexDiscount),
          a3Multiplier: Number(a3Multiplier),
          upiId: upiId.trim(),
          upiDisplayName: upiDisplayName.trim(),
        }),
      });
      setActionMsg("Shop rates and UPI settings saved with audit log.");
      await loadAll(token);
    } catch (err) {
      setDashError(
        err instanceof Error ? err.message : "Failed to update settings."
      );
    } finally {
      setSavingSettings(false);
    }
  }

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setDashError("");
    setActionMsg("");
    if (newPassword !== confirmPassword) {
      setDashError("New password and confirmation do not match.");
      return;
    }
    setChangingPassword(true);
    try {
      await apiRequest("/api/shop/change-password", {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ currentPassword, newPassword }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setActionMsg("Password changed successfully. Use the new password next time you log in.");
    } catch (err) {
      setDashError(err instanceof Error ? err.message : "Failed to change password.");
    } finally {
      setChangingPassword(false);
    }
  }

  async function handleAddStaff(e: React.FormEvent) {
    e.preventDefault();
    setAddingStaff(true);
    setDashError("");
    setActionMsg("");
    try {
      await apiRequest("/api/shop/staff", {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: staffName.trim(),
          mobile: staffMobile.trim(),
          password: staffPassword,
        }),
      });
      setStaffName("");
      setStaffMobile("");
      setStaffPassword("");
      setActionMsg("Staff account created.");
      const st = await apiRequest<{ success: boolean; staff: StaffMember[] }>(
        "/api/shop/staff",
        { token }
      );
      setStaff(st.staff ?? []);
    } catch (err) {
      setDashError(err instanceof Error ? err.message : "Failed to add staff.");
    } finally {
      setAddingStaff(false);
    }
  }

  async function handleDeleteStaff(staffId: number) {
    setDashError("");
    try {
      await apiRequest(`/api/shop/staff/${staffId}`, {
        method: "DELETE",
        token,
      });
      setStaff((prev) => prev.filter((s) => s.id !== staffId));
    } catch (err) {
      setDashError(
        err instanceof Error ? err.message : "Failed to remove staff."
      );
    }
  }

  async function handleExport(fmt: "xlsx" | "pdf" | "csv") {
    setExportingFmt(fmt);
    setDashError("");
    try {
      await downloadProtectedFile(
        `/api/shop/reports/export?fromDate=${encodeURIComponent(fromDate)}&toDate=${encodeURIComponent(toDate)}&format=${fmt}`,
        token,
        `${shop?.shop_code ?? "report"}_${fromDate}_${toDate}.${fmt}`
      );
    } catch (err) {
      setDashError(
        err instanceof Error ? err.message : "Failed to export report."
      );
    } finally {
      setExportingFmt("");
    }
  }

  if (!hydrated) {
    return (
      <div className="py-12 text-center text-sm text-muted-foreground">
        Loading Shop Dashboard...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-md py-8">
        <Card className="border-border shadow-sm">
          <CardHeader>
            <div className="mb-2 flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <Store className="size-5" />
            </div>
            <CardTitle className="text-xl">{t("dashLoginTitle")}</CardTitle>
            <CardDescription>
              Sign in with your cybercafe mobile and password. New shop?{" "}
              <Link href="/register/" className="font-semibold text-primary underline">
                Register for ₹50/month or redeem a Super Admin code
              </Link>
              .
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loginError && (
              <Alert variant="destructive" className="mb-4">
                <AlertCircle className="size-4" />
                <AlertTitle>Sign-In Failed</AlertTitle>
                <AlertDescription className="space-y-2">
                  <p>{loginError}</p>
                  {loginError.toLowerCase().includes("membership") && (
                    <div className="flex flex-wrap gap-2 pt-1">
                      <Link
                        href={`/register/?mode=pay&mobile=${encodeURIComponent(loginMobile.trim())}`}
                        className="inline-flex h-8 items-center rounded-md bg-primary px-3 text-xs font-semibold text-primary-foreground hover:bg-primary/90"
                      >
                        Pay ₹50/mo Now
                      </Link>
                      <Link
                        href={`/register/?mode=redeem&mobile=${encodeURIComponent(loginMobile.trim())}`}
                        className="inline-flex h-8 items-center rounded-md border border-border bg-card px-3 text-xs font-semibold text-foreground hover:bg-muted"
                      >
                        Redeem Super Admin Code
                      </Link>
                    </div>
                  )}
                </AlertDescription>
              </Alert>
            )}
            <form onSubmit={handleLogin} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="shop-login-mobile">{t("mobileLabel")}</Label>
                <Input
                  id="shop-login-mobile"
                  value={loginMobile}
                  onChange={(e) => setLoginMobile(e.target.value)}
                  placeholder="9876543210"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="shop-login-password">
                  {t("passwordLabel")}
                </Label>
                <Input
                  id="shop-login-password"
                  type="password"
                  value={loginPassword}
                  onChange={(e) => setLoginPassword(e.target.value)}
                  required
                />
              </div>
              <Button
                type="submit"
                disabled={loginLoading}
                className="h-10 w-full bg-primary text-primary-foreground hover:bg-primary/90"
              >
                {loginLoading ? "Signing in..." : t("loginBtn")}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    );
  }

  const pendingCount = orders.filter((o) =>
    ["PAYMENT_PENDING", "QUEUED", "ON_HOLD"].includes(o.print_status)
  ).length;

  const filteredReportOrders = reportOrders.filter((ro) => {
    const q = historySearch.trim().toLowerCase();
    if (!q) return true;
    return (
      ro.order_code.toLowerCase().includes(q) ||
      (ro.customer_name ?? "").toLowerCase().includes(q) ||
      (ro.customer_phone ?? "").toLowerCase().includes(q) ||
      (ro.upi_utr ?? "").toLowerCase().includes(q)
    );
  });

  const statusFilterLabels: Record<string, string> = {
    ALL: "All Statuses",
    PAYMENT_PENDING: "PAYMENT_PENDING",
    QUEUED: "QUEUED",
    PRINTING: "PRINTING",
    COMPLETED: "COMPLETED",
    ON_HOLD: "ON_HOLD",
    FAILED: "FAILED",
    CANCELLED: "CANCELLED",
  };

  return (
    <div className="min-w-0 space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-4 shadow-xs print:hidden">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold text-foreground">
              {shop?.shop_name ?? t("dashTitle")}
            </h1>
            {shop && (
              <Badge variant="outline" className="font-mono">
                {shop.shop_code}
              </Badge>
            )}
            <Badge className="bg-primary/10 text-primary hover:bg-primary/15 dark:bg-primary/20 dark:text-indigo-200">
              {userRole}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            Signed in as {userName} • Customer link:{" "}
            <span className="font-mono text-primary">
              /p/{shop?.shop_slug || shop?.shop_code || ""}
            </span>{" "}
            • Machine:{" "}
            <span className="font-mono">{shop?.machine_id || "Unbound"}</span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={loadingDash}
            onClick={() =>
              void loadAll(token, statusFilter, searchQuery, fromDate, toDate)
            }
          >
            <RefreshCw
              className={cn("mr-1.5 size-3.5", loadingDash && "animate-spin")}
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

      {/* Live Printer Status & Plan Expiry Row */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 print:hidden">
        <Card className="border-border">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription className="flex items-center gap-1.5 font-medium text-foreground/80">
                <Printer className="size-4 text-primary" />
                {t("printerStatusTitle")}
              </CardDescription>
              <StatusBadge status={!shop?.agent_last_seen ? "UNPAIRED" : isAgentStale ? "OFFLINE" : shop.printer_status || "CONNECTED"} />
            </div>
            <CardTitle className="text-sm font-semibold text-foreground">
              {shop?.printer_name || "Connect your shop printer"}
            </CardTitle>
            <CardDescription className="text-xs">
              {shop?.printer_message ||
                (shop?.agent_last_seen
                  ? `Last sync: ${shop.agent_last_seen.slice(0, 19).replace("T", " ")}`
                  : "Open this setup on the Windows PC connected to your printer.")}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Button onClick={() => setSetup(!setup)} aria-expanded={setup}>
              <Printer className="mr-2 size-4" />{setup ? "Close setup" : "Connect printer"}
            </Button>
            {setup && <div className="space-y-4 rounded-lg border border-border bg-muted/50 p-4 text-sm">
              <p><strong>1. Open the Windows agent</strong><br />
                {agentDownloadUrl.startsWith("http://") || agentDownloadUrl.startsWith("https://") ? (
                  <a className="text-primary underline" href={agentDownloadUrl} target="_blank" rel="noopener noreferrer">Download Print Agent for Windows</a>
                ) : (
                  <a className="text-primary underline" href={agentDownloadUrl} download>Download Print Agent for Windows</a>
                )}, extract the ZIP and run the EXE.</p>
              <div><strong>2. Pair this PC</strong><p className="text-muted-foreground">In Shop Login, paste this Cloud Server URL. Under “Connect with Shop ID &amp; Token”, enter the Shop ID and agent token.</p>
                <label className="mt-2 block text-xs font-medium">Cloud Server URL<Input className="mt-1 bg-background" readOnly value={new URL(apiUrl("/"), window.location.origin).origin} onFocus={e => e.target.select()} /></label>
                <label className="mt-2 block text-xs font-medium">Shop ID<Input className="mt-1 bg-background" readOnly value={shop?.shop_code || ""} onFocus={e => e.target.select()} /></label>
                {shop?.machine_id && !pairKey && (
                  <p className="mt-2 text-xs text-muted-foreground">A PC is already paired. If you lost its token, generate a replacement to connect again.</p>
                )}
                {userRole === "SHOPKEEPER" ? pairKey ? (
                  <>
                    <label className="mt-2 block text-xs font-medium">
                      Agent token
                      <Input className="mt-1 bg-background" readOnly value={pairKey} onFocus={e => e.target.select()} />
                    </label>
                    <Button className="mt-2" onClick={async () => {
                      try {
                        await navigator.clipboard.writeText(pairKey);
                        setConnectMessage("Token copied. Paste it into the agent and click Connect Agent.");
                      } catch {
                        setConnectMessage("Select the agent token above and copy it manually.");
                      }
                    }}>Copy agent token</Button>
                  </>
                ) : (
                  <Button className="mt-2" disabled={pairBusy} onClick={async () => {
                    if (shop?.machine_id && !window.confirm("Replace the existing pairing? The old token will stop working. Connect your PC using the new token.")) return;
                    setPairBusy(true);
                    setConnectMessage("");
                    try {
                      const result = await apiRequest<{ agentToken: string }>(`/api/shop/pair-agent${shop?.machine_id ? "?replace=true" : ""}`, { method: "POST", token });
                      setPairKey(result.agentToken);
                      setConnectMessage("Copy this token into the Windows agent, then click Connect Agent.");
                      setShop(current => current ? { ...current, machine_id: "" } : current);
                    } catch (err) {
                      setConnectMessage(err instanceof Error ? err.message : "Could not generate an agent token.");
                    } finally {
                      setPairBusy(false);
                    }
                  }}>{pairBusy ? "Generating…" : shop?.machine_id ? "Generate replacement token" : "Generate agent token"}</Button>
                ) : (
                  <p className="mt-2 text-xs text-muted-foreground">Ask the shop owner to pair this PC.</p>
                )}
                <p className="mt-2 text-xs text-primary" aria-live="polite">{connectMessage}</p>
              </div>
              <p><strong>3. Choose the printer</strong><br />In agent Settings, choose your Windows printer under Default Printer and save. Its name and health will appear here automatically.</p>
            </div>}
          </CardContent>
        </Card>

        <Card className="border-border">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between gap-2">
              <CardDescription className="flex items-center gap-1.5 font-medium text-foreground/80">
                <CalendarClock className="size-4 text-primary" />
                {t("planExpiryTitle")}
              </CardDescription>
              {shop?.isFreeTier ? (
                <Badge
                  variant="outline"
                  className="border-emerald-300 bg-emerald-50 font-mono text-[11px] font-semibold text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300"
                >
                  FREE FOREVER
                </Badge>
              ) : (
                daysUntilExpiry !== null && (
                  <Badge
                    variant="outline"
                    className={cn(
                      "font-mono text-[11px] font-semibold",
                      daysUntilExpiry <= 0
                        ? "border-red-300 bg-red-50 text-red-700 dark:border-red-500/30 dark:bg-red-500/15 dark:text-red-300"
                        : daysUntilExpiry <= 7
                          ? "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-300"
                          : "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300"
                    )}
                  >
                    {daysUntilExpiry <= 0
                      ? "EXPIRED"
                      : `${daysUntilExpiry}d left`}
                  </Badge>
                )
              )}
            </div>
            <CardTitle className="text-sm font-semibold text-foreground">
              {shop?.isFreeTier
                ? "Complimentary Lifetime Plan (₹0/mo)"
                : `Expires: ${shop?.expires_at?.slice(0, 10) ?? "—"}`}
            </CardTitle>
            <CardDescription className="text-xs">
              Shop status: <strong>{shop?.status ?? "ACTIVE"}</strong>
              {shop?.isFreeTier
                ? " — Unlimited free access active."
                : daysUntilExpiry !== null && daysUntilExpiry <= 0
                  ? " — Ordering is blocked until renewed (₹50/mo)."
                  : " — Accepting customer uploads."}
            </CardDescription>
            {!shop?.isFreeTier && (
              <div className="pt-2">
                <Link
                  href={`/register/?mode=pay&mobile=${encodeURIComponent(shop?.mobile ?? "")}`}
                  className="inline-flex h-8 items-center rounded-md border border-primary/25 bg-primary/10 px-3 text-xs font-semibold text-primary hover:bg-primary/20"
                >
                  Renew ₹50 / mo →
                </Link>
              </div>
            )}
          </CardHeader>
        </Card>
      </div>

      {dashError && (
        <Alert variant="destructive" className="print:hidden">
          <AlertCircle className="size-4" />
          <AlertTitle>Dashboard Error</AlertTitle>
          <AlertDescription>{dashError}</AlertDescription>
        </Alert>
      )}
      {actionMsg && (
        <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100 print:hidden">
          <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
          <AlertTitle>Success</AlertTitle>
          <AlertDescription>{actionMsg}</AlertDescription>
        </Alert>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 print:hidden">
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>{t("todayOrders")}</CardDescription>
            <CardTitle className="text-2xl font-bold">
              {reportSummary?.orders ?? 0}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>{t("todayPages")}</CardDescription>
            <CardTitle className="text-2xl font-bold">
              {reportSummary?.pages ?? 0}
            </CardTitle>
            <CardDescription className="text-[11px]">
              B&W: <strong>{reportSummary?.bwPages ?? 0}</strong> • Color:{" "}
              <strong>{reportSummary?.colorPages ?? 0}</strong>
            </CardDescription>
          </CardHeader>
        </Card>
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>{t("todayEarnings")}</CardDescription>
            <CardTitle className="text-2xl font-bold text-emerald-600 dark:text-emerald-400">
              {formatINR(reportSummary?.earnings ?? 0)}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-border">
          <CardHeader className="pb-1">
            <CardDescription>{t("pendingQueue")}</CardDescription>
            <CardTitle className="text-2xl font-bold text-amber-600 dark:text-amber-400">
              {pendingCount}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      <Tabs
        value={activeTab}
        onValueChange={(val) => setActiveTab(String(val))}
        className="min-w-0 w-full space-y-4"
      >
        <TabsList className="flex h-auto w-full max-w-full flex-wrap justify-start gap-1 bg-muted/80 p-1 print:hidden">
          <TabsTrigger value="queue" className="gap-1.5 text-xs sm:text-sm">
            <Printer className="size-3.5" />
            {t("tabQueue")}
          </TabsTrigger>
          <TabsTrigger value="reports" className="gap-1.5 text-xs sm:text-sm">
            <FileSpreadsheet className="size-3.5" />
            {t("tabReports")}
          </TabsTrigger>
          <TabsTrigger value="settings" className="gap-1.5 text-xs sm:text-sm">
            <Settings className="size-3.5" />
            {t("tabSettings")}
          </TabsTrigger>
          <TabsTrigger value="poster" className="gap-1.5 text-xs sm:text-sm">
            <QrCode className="size-3.5" />
            {t("tabPoster")}
          </TabsTrigger>
          {userRole === "SHOPKEEPER" && (
            <TabsTrigger value="staff" className="gap-1.5 text-xs sm:text-sm">
              <Users className="size-3.5" />
              {t("tabStaff")}
            </TabsTrigger>
          )}
        </TabsList>

        {/* TAB 1: LIVE PRINT QUEUE */}
        <TabsContent value="queue" className="space-y-4">
          <Card className="border-border">
            <CardHeader className="pb-3">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
                <div className="flex flex-1 flex-col gap-2 sm:flex-row">
                  <div className="w-full sm:w-48">
                    <Label htmlFor="queue-status-filter" className="text-xs">
                      Filter Status
                    </Label>
                    <Select
                      value={statusFilter}
                      onValueChange={(v) => {
                        const next = v ?? "ALL";
                        setStatusFilter(next);
                        void loadOrders(token, next, searchQuery);
                      }}
                    >
                      <SelectTrigger
                        id="queue-status-filter"
                        className="mt-1 w-full"
                      >
                        <SelectValue>
                          {statusFilterLabels[statusFilter] ?? statusFilter}
                        </SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        {Object.entries(statusFilterLabels).map(
                          ([val, label]) => (
                            <SelectItem key={val} value={val}>
                              {label}
                            </SelectItem>
                          )
                        )}
                      </SelectContent>
                    </Select>
                  </div>

                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      void loadOrders(token, statusFilter, searchQuery);
                    }}
                    className="flex min-w-0 flex-1 items-end gap-2"
                  >
                    <div className="min-w-0 flex-1">
                      <Label htmlFor="queue-search-input" className="text-xs">
                        Search Code / Name / Phone / UTR
                      </Label>
                      <Input
                        id="queue-search-input"
                        className="mt-1"
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        placeholder="ORD-... or UTR..."
                      />
                    </div>
                    <Button type="submit" variant="secondary">
                      Search
                    </Button>
                  </form>
                </div>
              </div>
            </CardHeader>

            <CardContent>
              {orders.length === 0 ? (
                <div className="rounded-xl border border-dashed border-border py-10 text-center text-sm text-muted-foreground">
                  No print orders match the current filter.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Order</TableHead>
                        <TableHead>Customer & Files</TableHead>
                        <TableHead>Print Specs</TableHead>
                        <TableHead>Payment</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead className="text-right">Actions</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {orders.map((o) => {
                        const fileText =
                          o.files
                            ?.map((f) => `${f.original_filename} (${f.page_count}p)`)
                            .join(", ") || "Document";
                        return (
                          <TableRow key={o.id}>
                            <TableCell className="align-top font-mono text-xs font-semibold">
                              <div>{o.order_code}</div>
                              <div className="text-[11px] font-normal text-muted-foreground">
                                {o.created_at.slice(0, 16).replace("T", " ")}
                              </div>
                            </TableCell>
                            <TableCell className="max-w-[220px] align-top text-xs">
                              <div className="font-medium text-foreground">
                                {o.customer_name || "Walk-in"}{" "}
                                {o.customer_phone ? `(${o.customer_phone})` : ""}
                              </div>
                              <div className="truncate text-muted-foreground" title={fileText}>
                                {fileText}
                              </div>
                            </TableCell>
                            <TableCell className="align-top text-xs">
                              <div>
                                {o.billed_pages}p × {o.copies} •{" "}
                                {o.color_mode.toUpperCase()}
                              </div>
                              <div className="text-muted-foreground">
                                {o.paper_size} • {o.duplex_mode}
                              </div>
                            </TableCell>
                            <TableCell className="align-top text-xs">
                              <div className="font-semibold text-foreground">
                                {formatINR(o.calculated_amount)}
                              </div>
                              <div className="mt-0.5 flex flex-wrap items-center gap-1">
                                <Badge variant="secondary" className="text-[10px]">
                                  {o.payment_method}
                                </Badge>
                                <StatusBadge status={o.payment_status} />
                              </div>
                              {o.upi_utr && (
                                <div className="mt-1 font-mono text-[11px] text-emerald-600 dark:text-emerald-400">
                                  UTR: {o.upi_utr}
                                </div>
                              )}
                            </TableCell>
                            <TableCell className="align-top">
                              <StatusBadge status={o.print_status} />
                              {o.hold_reason && (
                                <div className="mt-1 max-w-[160px] text-[11px] text-rose-600 dark:text-rose-400">
                                  {o.hold_reason}
                                </div>
                              )}
                            </TableCell>
                            <TableCell className="align-top text-right">
                              <div className="flex flex-wrap justify-end gap-1.5">
                                {o.payment_status === "PENDING" && (
                                  <Button
                                    type="button"
                                    size="xs"
                                    className="bg-emerald-600 text-white hover:bg-emerald-700"
                                    onClick={() => void handleVerifyPayment(o.id)}
                                  >
                                    Verify Payment
                                  </Button>
                                )}
                                {(o.print_status === "ON_HOLD" ||
                                  o.print_status === "FAILED") && (
                                  <Button
                                    type="button"
                                    size="xs"
                                    variant="secondary"
                                    onClick={() =>
                                      void handleUpdateOrderStatus(o.id, "QUEUED")
                                    }
                                  >
                                    <RotateCcw className="mr-1 size-3" />
                                    Retry
                                  </Button>
                                )}
                                {o.print_status !== "COMPLETED" &&
                                  o.print_status !== "CANCELLED" && (
                                    <Button
                                      type="button"
                                      size="xs"
                                      variant="outline"
                                      onClick={() =>
                                        void handleUpdateOrderStatus(
                                          o.id,
                                          "CANCELLED"
                                        )
                                      }
                                    >
                                      Cancel
                                    </Button>
                                  )}
                              </div>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* TAB 2: RATES & UPI SETTINGS */}
        <TabsContent value="settings" className="space-y-4">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="border-border lg:col-span-5">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-lg">
                  <IndianRupee className="size-5 text-primary" />
                  Print Rates & UPI ID
                </CardTitle>
                <CardDescription>
                  You set your own prices (₹0–₹1000). Every rate update is
                  recorded in the audit log; existing orders keep their price
                  snapshot.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {userRole !== "SHOPKEEPER" ? (
                  <Alert>
                    <AlertCircle className="size-4" />
                    <AlertTitle>View Only</AlertTitle>
                    <AlertDescription>
                      Only the shopkeeper account can change print prices or
                      UPI VPA.
                    </AlertDescription>
                  </Alert>
                ) : (
                  <form onSubmit={handleSaveSettings} className="space-y-3.5">
                    <fieldset className="flex flex-wrap gap-2 rounded-lg border border-border bg-muted/40 p-3">
                      <legend className="px-1 text-xs font-medium text-muted-foreground">Print options available at your shop</legend>
                      {([["allowColor","Colour"],["allowDuplex","Double-sided"],["allowA3","A3"],["allowA5","A5"],["allowA6","A6"],["allowA7","A7"],["allowLetter","Letter"],["allowLegal","Legal"]] as const).map(([key,label]) => (
                        <label
                          key={key}
                          className={cn(
                            "inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition",
                            options[key]
                              ? "border-primary/40 bg-primary/10 text-primary"
                              : "border-border bg-background text-muted-foreground"
                          )}
                        >
                          <input type="checkbox" checked={options[key]} onChange={e => setOptions({...options,[key]:e.target.checked})} />
                          {label}
                        </label>
                      ))}
                    </fieldset>
                    <div className="grid grid-cols-2 gap-3">
                      <div className="space-y-1">
                        <Label htmlFor="set-rate-bw">B&W Rate (₹/pg)</Label>
                        <Input
                          id="set-rate-bw"
                          type="number"
                          step="0.01"
                          min="0"
                          max="1000"
                          value={rateBw}
                          onChange={(e) => setRateBw(e.target.value)}
                          required
                        />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="set-rate-color">
                          Color Rate (₹/pg)
                        </Label>
                        <Input
                          id="set-rate-color"
                          type="number"
                          step="0.01"
                          min="0"
                          max="1000"
                          value={rateColor}
                          onChange={(e) => setRateColor(e.target.value)}
                          required
                        />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="set-duplex-disc">
                          Duplex Discount (₹/page)
                        </Label>
                        <Input
                          id="set-duplex-disc"
                          type="number"
                          step="0.5"
                          min="0"
                          max="100"
                          value={duplexDiscount}
                          onChange={(e) => setDuplexDiscount(e.target.value)}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="set-a3-mult">A3 Multiplier (×)</Label>
                        <Input
                          id="set-a3-mult"
                          type="number"
                          step="0.1"
                          min="1"
                          max="10"
                          value={a3Multiplier}
                          onChange={(e) => setA3Multiplier(e.target.value)}
                        />
                      </div>
                    </div>

                    <div className="space-y-1">
                      <Label htmlFor="set-upi-id">Shop UPI ID (VPA)</Label>
                      <Input
                        id="set-upi-id"
                        value={upiId}
                        onChange={(e) => setUpiId(e.target.value)}
                        placeholder="shopname@upi"
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="set-upi-name">UPI Display Name</Label>
                      <Input
                        id="set-upi-name"
                        value={upiDisplayName}
                        onChange={(e) => setUpiDisplayName(e.target.value)}
                        placeholder="Shop Cybercafe"
                      />
                    </div>

                    <Button
                      type="submit"
                      disabled={savingSettings}
                      className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                    >
                      {savingSettings ? (
                        <>
                          <Loader2 className="mr-2 size-4 animate-spin" />
                          Saving...
                        </>
                      ) : (
                        "Save Shop Settings"
                      )}
                    </Button>
                  </form>
                )}
              </CardContent>
            </Card>

            <Card className="border-border lg:col-span-7">
              <CardHeader>
                <CardTitle className="text-lg">Rate Change Audit Log</CardTitle>
                <CardDescription>
                  Immutable history of price and UPI changes for this shop
                </CardDescription>
              </CardHeader>
              <CardContent>
                {rateAudits.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border py-8 text-center text-xs text-muted-foreground">
                    No rate updates recorded yet.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Changed At</TableHead>
                          <TableHead>By</TableHead>
                          <TableHead>B&W Rate</TableHead>
                          <TableHead>Color Rate</TableHead>
                          <TableHead>UPI VPA</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {rateAudits.map((log) => (
                          <TableRow key={log.id}>
                            <TableCell className="font-mono text-xs">
                              {log.changed_at.slice(0, 16).replace("T", " ")}
                            </TableCell>
                            <TableCell className="text-xs">
                              {log.changed_by_name || "Shopkeeper"}
                            </TableCell>
                            <TableCell className="text-xs">
                              ₹{log.old_rate_bw} →{" "}
                              <strong>₹{log.new_rate_bw}</strong>
                            </TableCell>
                            <TableCell className="text-xs">
                              ₹{log.old_rate_color} →{" "}
                              <strong>₹{log.new_rate_color}</strong>
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {log.new_upi_id || "—"}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </CardContent>
            </Card>

            {userRole === "SHOPKEEPER" && (
              <Card className="border-border lg:col-span-5">
                <CardHeader>
                  <CardTitle className="text-lg">Change Login Password</CardTitle>
                  <CardDescription>
                    Confirm the current password before setting a new password.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handleChangePassword} className="space-y-3">
                    <div className="space-y-1">
                      <Label htmlFor="current-password">Current Password</Label>
                      <Input id="current-password" type="password" autoComplete="current-password" required value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-password">New Password</Label>
                      <Input id="new-password" type="password" autoComplete="new-password" minLength={8} required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="confirm-password">Confirm New Password</Label>
                      <Input id="confirm-password" type="password" autoComplete="new-password" minLength={8} required value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} />
                    </div>
                    <Button type="submit" disabled={changingPassword} className="w-full bg-primary text-primary-foreground hover:bg-primary/90">
                      {changingPassword ? <><Loader2 className="mr-2 size-4 animate-spin" />Changing...</> : "Change Password"}
                    </Button>
                  </form>
                </CardContent>
              </Card>
            )}
          </div>
        </TabsContent>

        {/* TAB 3: REPORTS & EXPORT */}
        <TabsContent value="reports" className="space-y-4">
          <Card className="border-border">
            <CardHeader>
              <CardTitle className="text-lg">
                Date-Range Revenue & Print Export
              </CardTitle>
              <CardDescription>
                Export your shopkeeper earnings statement as Excel (.xlsx), PDF,
                or CSV.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="flex flex-wrap items-end gap-3">
                <div className="space-y-1">
                  <Label htmlFor="rep-from-date">From Date</Label>
                  <Input
                    id="rep-from-date"
                    type="date"
                    value={fromDate}
                    onChange={(e) => setFromDate(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="rep-to-date">To Date</Label>
                  <Input
                    id="rep-to-date"
                    type="date"
                    value={toDate}
                    onChange={(e) => setToDate(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="rep-search">Search History</Label>
                  <Input
                    id="rep-search"
                    value={historySearch}
                    onChange={(e) => setHistorySearch(e.target.value)}
                    placeholder="Order / Customer / UTR"
                  />
                </div>
                <Button
                  type="button"
                  disabled={loadingReport}
                  onClick={() => void loadReport(token, fromDate, toDate)}
                >
                  {loadingReport ? "Loading..." : "Load Report"}
                </Button>

                <div className="flex flex-wrap gap-2 sm:ml-auto">
                  {(["xlsx", "pdf", "csv"] as const).map((fmt) => (
                    <Button
                      key={fmt}
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={exportingFmt === fmt}
                      onClick={() => void handleExport(fmt)}
                    >
                      <Download className="mr-1.5 size-3.5" />
                      {exportingFmt === fmt
                        ? "Downloading..."
                        : `Export ${fmt.toUpperCase()}`}
                    </Button>
                  ))}
                </div>
              </div>

              {reportSummary && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">Completed</div>
                    <div className="text-lg font-bold">
                      {reportSummary.orders}
                    </div>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">B&W Pages</div>
                    <div className="text-lg font-bold">
                      {reportSummary.bwPages}
                    </div>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">Color Pages</div>
                    <div className="text-lg font-bold">
                      {reportSummary.colorPages}
                    </div>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">UPI Earnings</div>
                    <div className="text-lg font-bold text-primary">
                      {formatINR(reportSummary.byPaymentMethod?.UPI ?? 0)}
                    </div>
                  </div>
                  <div className="rounded-lg border border-border/60 bg-muted/50 p-3">
                    <div className="text-xs text-muted-foreground">Total Revenue</div>
                    <div className="text-lg font-bold text-emerald-600 dark:text-emerald-400">
                      {formatINR(reportSummary.earnings)}
                    </div>
                  </div>
                </div>
              )}

              {filteredReportOrders.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border py-8 text-center text-xs text-muted-foreground">
                  No orders in the selected date range.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Order Code</TableHead>
                        <TableHead>Customer</TableHead>
                        <TableHead>Pages × Copies</TableHead>
                        <TableHead>Payment</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead className="text-right">Amount</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {filteredReportOrders.map((ro) => (
                        <TableRow key={ro.order_code}>
                          <TableCell className="font-mono text-xs">
                            {ro.order_code}
                          </TableCell>
                          <TableCell className="text-xs">
                            {ro.customer_name || "Walk-in"}
                          </TableCell>
                          <TableCell className="text-xs">
                            {ro.billed_pages} × {ro.copies} ({ro.color_mode})
                          </TableCell>
                          <TableCell className="text-xs">
                            {ro.payment_method} / {ro.payment_status}
                          </TableCell>
                          <TableCell>
                            <StatusBadge status={ro.print_status} />
                          </TableCell>
                          <TableCell className="text-right text-xs font-semibold">
                            {formatINR(ro.calculated_amount)}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* TAB 4: PRINTABLE SHOP QR POSTER */}
        <TabsContent value="poster" className="space-y-4">
          <Card className="border-border print:border-0 print:shadow-none">
            <CardHeader className="print:hidden">
              <CardTitle className="flex items-center gap-2 text-lg">
                <QrCode className="size-5 text-primary" />
                Customer Scan &amp; Print QR Poster
              </CardTitle>
              <CardDescription>
                Display this QR code at your counter. Scanning opens your upload
                page directly without login.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              {!qrPoster ? (
                <div className="py-8 text-center text-xs text-muted-foreground">
                  Loading shop QR poster...
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap gap-2 print:hidden">
                    <Button
                      type="button"
                      className="bg-primary text-primary-foreground hover:bg-primary/90"
                      onClick={() => window.print()}
                    >
                      <Printer className="mr-1.5 size-4" />
                      Print A4 Poster
                    </Button>
                    <a
                      href={qrPoster.qrDataUrl}
                      download={`${qrPoster.shopCode}_QR.png`}
                      className="inline-flex h-8 items-center rounded-lg border border-border bg-card px-3 text-xs font-medium text-foreground hover:bg-muted"
                    >
                      <Download className="mr-1.5 size-3.5" />
                      Download QR PNG
                    </a>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        void navigator.clipboard?.writeText(qrPoster.printUrl);
                        setActionMsg(`Copied customer link: ${qrPoster.printUrl}`);
                        toast.add({ title: "Customer link copied", type: "success" });
                      }}
                    >
                      <Copy className="mr-1.5 size-3.5" />
                      Copy /p/{qrPoster.shopSlug} Link
                    </Button>
                  </div>

                  {/* Always light-paper contrast so printed A4 poster scans reliably */}
                  <div className="mx-auto max-w-lg rounded-2xl border-4 border-double border-slate-900 bg-white p-6 text-center text-slate-900 shadow-xs">
                    <div className="inline-block rounded-full bg-rose-700 px-4 py-1 text-[11px] font-bold tracking-wider text-white uppercase">
                      Self-Service Cloud Printing
                    </div>
                    <h2 className="mt-3 text-2xl font-extrabold text-slate-900">
                      {qrPoster.shopName}
                    </h2>
                    <p className="mt-1 text-xs font-medium text-slate-600">
                      स्कैन करें, PDF अपलोड करें और तुरंत प्रिंट पाएं • Scan QR
                      &amp; Print Instantly
                    </p>
                    <div className="mt-4 inline-block rounded-2xl border-2 border-slate-900 bg-slate-50 p-3">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={qrPoster.qrDataUrl}
                        alt={`QR Poster for ${qrPoster.shopName}`}
                        className="size-56 object-contain"
                      />
                    </div>
                    <div className="mt-3 flex flex-wrap justify-center gap-2">
                      <Badge
                        variant="outline"
                        className="border-slate-900 bg-white font-mono text-xs font-bold text-slate-900"
                      >
                        CODE: {qrPoster.shopCode}
                      </Badge>
                      {qrPoster.upiId && (
                        <Badge className="bg-emerald-50 text-emerald-800 hover:bg-emerald-50">
                          UPI: {qrPoster.upiId}
                        </Badge>
                      )}
                    </div>
                    <p className="mt-2 break-all font-mono text-[11px] text-slate-500">
                      {qrPoster.printUrl}
                    </p>
                    <p className="mt-4 text-xs font-semibold text-slate-500">
                      Powered by Ankit Roy Print
                    </p>
                  </div>
                </>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* TAB 5: STAFF ACCOUNTS */}
        {userRole === "SHOPKEEPER" && (
          <TabsContent value="staff" className="space-y-4">
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
              <Card className="border-border lg:col-span-5">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-lg">
                    <UserPlus className="size-5 text-primary" />
                    Add Operator / Staff
                  </CardTitle>
                  <CardDescription>
                    Staff can view queue & verify counter payments, but cannot
                    alter rates or UPI settings.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handleAddStaff} className="space-y-3">
                    <div className="space-y-1">
                      <Label htmlFor="staff-name">Staff Name</Label>
                      <Input
                        id="staff-name"
                        value={staffName}
                        onChange={(e) => setStaffName(e.target.value)}
                        required
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="staff-mobile">Mobile Number</Label>
                      <Input
                        id="staff-mobile"
                        value={staffMobile}
                        onChange={(e) => setStaffMobile(e.target.value)}
                        required
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="staff-password">
                        Password (min 8 chars)
                      </Label>
                      <Input
                        id="staff-password"
                        type="password"
                        value={staffPassword}
                        onChange={(e) => setStaffPassword(e.target.value)}
                        minLength={8}
                        required
                      />
                    </div>
                    <Button
                      type="submit"
                      disabled={addingStaff}
                      className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                    >
                      {addingStaff ? "Creating..." : "Create Staff Login"}
                    </Button>
                  </form>
                </CardContent>
              </Card>

              <Card className="border-border lg:col-span-7">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-lg">
                    <FileText className="size-5 text-primary" />
                    Active Staff Accounts
                  </CardTitle>
                </CardHeader>
                <CardContent>
                  {staff.length === 0 ? (
                    <div className="rounded-lg border border-dashed border-border py-8 text-center text-xs text-muted-foreground">
                      No staff operators added yet.
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Name</TableHead>
                            <TableHead>Mobile</TableHead>
                            <TableHead className="text-right">Action</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {staff.map((st) => (
                            <TableRow key={st.id}>
                              <TableCell className="text-sm font-medium">
                                {st.name}
                              </TableCell>
                              <TableCell className="font-mono text-xs">
                                {st.mobile}
                              </TableCell>
                              <TableCell className="text-right">
                                <Button
                                  type="button"
                                  size="xs"
                                  variant="destructive"
                                  aria-label={`Remove ${st.name}`}
                                  onClick={() => void handleDeleteStaff(st.id)}
                                >
                                  <Trash2 className="mr-1 size-3" />
                                  Remove
                                </Button>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          </TabsContent>
        )}
      </Tabs>
    </div>
  );
}
