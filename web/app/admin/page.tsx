"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Copy,
  KeyRound,
  LogOut,
  PlusCircle,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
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
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  AdminShop,
  apiRequest,
  formatINR,
  getAdminToken,
  setAdminToken,
  subscribeAuth,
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

export default function AdminPanelPage() {
  const { t } = useI18n();

  const token = useSyncExternalStore(subscribeAuth, getAdminToken, () => "");
  const hydrated = useSyncExternalStore(EMPTY_SUB, () => true, () => false);

  const [mobile, setMobile] = useState("");
  const [password, setPassword] = useState("");
  const [loggingIn, setLoggingIn] = useState(false);
  const [loginError, setLoginError] = useState("");

  const [overview, setOverview] = useState<OverviewStats | null>(null);
  const [shops, setShops] = useState<AdminShop[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [inviteOutput, setInviteOutput] = useState<InviteResult | null>(null);
  const [copiedMsg, setCopiedMsg] = useState("");

  // Create cybercafe form
  const [shopName, setShopName] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [ownerMobile, setOwnerMobile] = useState("");
  const [city, setCity] = useState("");
  const [planDays, setPlanDays] = useState("30");
  const [rateBw, setRateBw] = useState("5");
  const [rateColor, setRateColor] = useState("10");
  const [upiId, setUpiId] = useState("");
  const [creating, setCreating] = useState(false);

  const loadData = useCallback(async (authToken: string) => {
    if (!authToken) return;
    setLoading(true);
    setError("");
    try {
      const [ovRes, shRes] = await Promise.all([
        apiRequest<{ success: boolean; stats: OverviewStats }>(
          "/api/admin/overview",
          { token: authToken }
        ),
        apiRequest<{ success: boolean; shops: AdminShop[] }>(
          "/api/admin/shops",
          { token: authToken }
        ),
      ]);
      setOverview(ovRes.stats);
      setShops(shRes.shops ?? []);
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Failed to load admin overview.";
      setError(msg);
      if (msg.toLowerCase().includes("401") || msg.toLowerCase().includes("token")) {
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
      const res = await apiRequest<{ success: boolean; token: string }>(
        "/api/admin/login",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ phone: mobile.trim(), password }),
        }
      );
      setAdminToken(res.token);
      setPassword("");
    } catch (err) {
      setLoginError(
        err instanceof Error ? err.message : "Admin login failed."
      );
    } finally {
      setLoggingIn(false);
    }
  }

  function handleLogout() {
    setAdminToken("");
    setShops([]);
    setOverview(null);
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
          planDays: Number(planDays) || 30,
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

  async function handleRenewShop(shopId: number) {
    try {
      await apiRequest(`/api/admin/shops/${shopId}/renew`, {
        method: "POST",
        token,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ days: 30 }),
      });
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
      await loadData(token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Machine reset failed.");
    }
  }

  function copyValue(label: string, val: string) {
    void navigator.clipboard?.writeText(val);
    setCopiedMsg(`Copied ${label}`);
    window.setTimeout(() => setCopiedMsg(""), 2000);
  }

  if (!hydrated) {
    return (
      <div className="py-12 text-center text-sm text-slate-500">
        Loading Admin Panel...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="mx-auto max-w-md py-8">
        <Card className="border-slate-200 shadow-sm">
          <CardHeader>
            <div className="mb-2 flex size-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <ShieldCheck className="size-5" />
            </div>
            <CardTitle className="text-xl">{t("adminLoginTitle")}</CardTitle>
            <CardDescription>
              Restricted to platform owner (Ankit Roy). Public shop
              self-registration is disabled.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loginError && (
              <Alert variant="destructive" className="mb-4">
                <AlertCircle className="size-4" />
                <AlertTitle>Admin Login Failed</AlertTitle>
                <AlertDescription>{loginError}</AlertDescription>
              </Alert>
            )}
            <form onSubmit={handleAdminLogin} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="admin-mobile">{t("mobileLabel")}</Label>
                <Input
                  id="admin-mobile"
                  value={mobile}
                  onChange={(e) => setMobile(e.target.value)}
                  placeholder="9999999999"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="admin-password">{t("passwordLabel")}</Label>
                <Input
                  id="admin-password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </div>
              <Button
                type="submit"
                disabled={loggingIn}
                className="h-10 w-full bg-indigo-600 text-white hover:bg-indigo-700"
              >
                {loggingIn ? "Signing in..." : t("loginBtn")}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-slate-900">
            <ShieldCheck className="size-5 text-indigo-600" />
            {t("adminTitle")}
          </h1>
          <p className="mt-1 text-xs text-slate-500">
            Invite-only cybercafe provisioning, renewals, machine locks, and
            platform volume.
          </p>
        </div>

        <div className="flex items-center gap-2">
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
          <AlertTitle>Admin Error</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {/* Platform KPI Overview */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card className="border-slate-200">
          <CardHeader className="pb-1">
            <CardDescription>Total Cybercafes</CardDescription>
            <CardTitle className="text-2xl font-bold">
              {overview?.totalShops ?? 0}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-slate-200">
          <CardHeader className="pb-1">
            <CardDescription>Active Shops</CardDescription>
            <CardTitle className="text-2xl font-bold text-emerald-700">
              {overview?.activeShops ?? 0}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-slate-200">
          <CardHeader className="pb-1">
            <CardDescription>Completed Orders</CardDescription>
            <CardTitle className="text-2xl font-bold">
              {overview?.completedOrders ?? 0}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card className="border-slate-200">
          <CardHeader className="pb-1">
            <CardDescription>Platform Print Volume</CardDescription>
            <CardTitle className="text-2xl font-bold text-indigo-700">
              {formatINR(overview?.platformPrintVolume ?? 0)}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Provisioned Credentials Alert */}
      {inviteOutput && (
        <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950">
          <CheckCircle2 className="size-4 text-emerald-600" />
          <AlertTitle className="flex flex-wrap items-center gap-2">
            Invite Ready for {inviteOutput.shopCode}
            {copiedMsg && (
              <Badge className="bg-emerald-700 text-white">{copiedMsg}</Badge>
            )}
          </AlertTitle>
          <AlertDescription className="mt-2 space-y-2 text-xs text-emerald-900">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-white/90 p-2 ring-1 ring-emerald-200">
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
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-white/90 p-2 ring-1 ring-emerald-200">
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

      {/* Create Cybercafe + Registered Shops */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="border-slate-200 lg:col-span-4">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <PlusCircle className="size-5 text-indigo-600" />
              {t("createShopTitle")}
            </CardTitle>
            <CardDescription>
              Generates an invite setup URL and Windows Print Agent token.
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
                    min="1"
                    max="3650"
                    value={planDays}
                    onChange={(e) => setPlanDays(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="new-rate-bw">B&W ₹</Label>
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
              <div className="space-y-1">
                <Label htmlFor="new-shop-upi">Initial UPI VPA (optional)</Label>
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
                className="w-full bg-indigo-600 text-white hover:bg-indigo-700"
              >
                {creating ? "Provisioning..." : "Create Shop & Generate Invite"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card className="min-w-0 border-slate-200 lg:col-span-8">
          <CardHeader>
            <CardTitle className="text-lg">Registered Cybercafes</CardTitle>
            <CardDescription>
              Manage shop activation, 30-day renewals, machine locks, and
              first-login invites.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {shops.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-200 py-8 text-center text-sm text-slate-500">
                No shops registered yet. Use the form on the left to add the
                first cybercafe.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Shop</TableHead>
                      <TableHead>Rates & UPI</TableHead>
                      <TableHead>Status & Expiry</TableHead>
                      <TableHead>Machine Lock</TableHead>
                      <TableHead className="text-right">Controls</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {shops.map((s) => (
                      <TableRow key={s.id}>
                        <TableCell className="align-top text-xs">
                          <div className="font-semibold text-slate-900">
                            {s.shop_name}
                          </div>
                          <div className="font-mono text-indigo-700">
                            {s.shop_code}
                          </div>
                          <div className="text-slate-500">
                            {s.owner_name} • {s.mobile}
                          </div>
                        </TableCell>
                        <TableCell className="align-top text-xs">
                          <div>
                            B&W ₹{s.rate_bw} • Color ₹{s.rate_color}
                          </div>
                          <div className="font-mono text-[11px] text-slate-500">
                            {s.upi_id || "No UPI"}
                          </div>
                          <div className="text-slate-600">
                            {s.order_count ?? 0} orders (
                            {formatINR(s.earnings ?? 0)})
                          </div>
                        </TableCell>
                        <TableCell className="align-top text-xs">
                          <StatusBadge status={s.status} />
                          <div className="mt-1 font-mono text-[11px] text-slate-500">
                            Exp: {s.expires_at?.slice(0, 10) ?? "—"}
                          </div>
                        </TableCell>
                        <TableCell className="align-top font-mono text-[11px] text-slate-600">
                          {s.machine_id || "Unbound"}
                        </TableCell>
                        <TableCell className="align-top text-right">
                          <div className="flex flex-wrap justify-end gap-1.5">
                            <Button
                              type="button"
                              size="xs"
                              variant={
                                s.status === "ACTIVE" ? "outline" : "default"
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
                              onClick={() => void handleRenewShop(s.id)}
                            >
                              +30d
                            </Button>
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              onClick={() => void handleReissueInvite(s.id)}
                            >
                              <KeyRound className="mr-1 size-3" />
                              Invite
                            </Button>
                            {s.machine_id && (
                              <Button
                                type="button"
                                size="xs"
                                variant="outline"
                                onClick={() => void handleResetMachine(s.id)}
                              >
                                <RotateCcw className="mr-1 size-3" />
                                Unlock PC
                              </Button>
                            )}
                          </div>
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
    </div>
  );
}
