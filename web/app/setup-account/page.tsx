"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { AlertCircle, CheckCircle2, KeyRound } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import { apiRequest, setShopToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

function SetupAccountInner() {
  const searchParams = useSearchParams();
  const { t } = useI18n();
  const urlToken = searchParams.get("token") ?? "";
  const [tokenOverride, setTokenOverride] = useState<string | null>(null);
  const token = tokenOverride ?? urlToken;
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<{
    shopCode: string;
    shopName: string;
    mobile: string;
  } | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!token.trim()) {
      setError("Invite token is required.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiRequest<{
        success: boolean;
        token: string;
        shopCode: string;
        shopName: string;
        mobile: string;
      }>("/api/auth/setup-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: token.trim(), password }),
      });
      setShopToken(res.token);
      setDone({
        shopCode: res.shopCode,
        shopName: res.shopName,
        mobile: res.mobile,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to activate account.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-md py-6">
      <Card className="border-border shadow-sm">
        <CardHeader>
          <div className="mb-2 flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <KeyRound className="size-5" aria-hidden="true" />
          </div>
          <CardTitle className="text-xl">{t("setupTitle")}</CardTitle>
          <CardDescription>{t("setupSubtitle")}</CardDescription>
        </CardHeader>
        <CardContent>
          {error && (
            <Alert variant="destructive" className="mb-4">
              <AlertCircle className="size-4" />
              <AlertTitle>Activation Error</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {done ? (
            <div className="space-y-4">
              <Alert className="border-emerald-300 bg-emerald-50 text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-950/35 dark:text-emerald-100">
                <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" />
                <AlertTitle>Account Activated!</AlertTitle>
                <AlertDescription className="text-emerald-800 dark:text-emerald-200">
                  Welcome <strong>{done.shopName}</strong> ({done.shopCode}).
                  Signed in with mobile <code>{done.mobile}</code>.
                </AlertDescription>
              </Alert>
              <Link
                href="/dashboard/"
                className="inline-flex h-10 w-full items-center justify-center rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:bg-primary/90"
              >
                Open Shopkeeper Dashboard
              </Link>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="invite-token">Invite Token</Label>
                <Input
                  id="invite-token"
                  value={token}
                  onChange={(e) => setTokenOverride(e.target.value)}
                  placeholder="inv_..."
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="new-password">New Password (min 8 chars)</Label>
                <Input
                  id="new-password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  minLength={8}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="confirm-password">Confirm Password</Label>
                <Input
                  id="confirm-password"
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  minLength={8}
                  required
                />
              </div>
              <Button
                type="submit"
                disabled={submitting}
                className="h-10 w-full bg-primary text-primary-foreground hover:bg-primary/90"
              >
                {submitting ? "Activating..." : "Set Password & Sign In"}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function SetupAccountPage() {
  return (
    <Suspense
      fallback={
        <div className="py-12 text-center text-sm text-muted-foreground">
          Loading invite setup...
        </div>
      }
    >
      <SetupAccountInner />
    </Suspense>
  );
}
