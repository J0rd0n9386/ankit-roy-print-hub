export type PrintStatus =
  | "PAYMENT_PENDING"
  | "QUEUED"
  | "PRINTING"
  | "ON_HOLD"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED";

export type PaymentMethod = "UPI" | "COUNTER" | "RAZORPAY";

export interface PublicShop {
  allowColor?: boolean;
  allowDuplex?: boolean;
  allowA3?: boolean;
  allowA5?: boolean;
  allowA6?: boolean;
  allowA7?: boolean;
  allowLetter?: boolean;
  allowLegal?: boolean;

  shopCode: string;
  shopSlug?: string;
  shopName: string;
  city?: string;
  rateBw: number;
  rateColor: number;
  duplexDiscount: number;
  a3Multiplier: number;
  upiEnabled: boolean;
  upiId?: string;
  upiDisplayName?: string;
  razorpayEnabled: boolean;
  counterEnabled: boolean;
}

export interface QuoteResponse {
  success: boolean;
  files: { filename: string; pages: number }[];
  uploadTokens: string[];
  totalPages: number;
  billedPages: number;
  totalAmount: number;
  breakdown?: string;
}

export interface CreateOrderResponse {
  success: boolean;
  orderCode: string;
  paymentMethod: PaymentMethod;
  paymentStatus: string;
  printStatus: PrintStatus;
  totalAmount: number;
  billedPages: number;
  upi?: {
    upiUri: string;
    upiId: string;
    qrDataUrl: string;
    amount: number;
  };
  razorpay?: {
    orderId: string;
    amountPaise: number;
    currency: string;
    keyId: string;
  };
}

export interface PublicOrder {
  order_code: string;
  payment_method: PaymentMethod;
  payment_status: string;
  upi_utr?: string | null;
  print_status: PrintStatus;
  copies: number;
  color_mode: string;
  duplex_mode: string;
  paper_size: string;
  orientation?: string;
  billed_pages: number;
  calculated_amount: number;
  hold_reason?: string | null;
  created_at: string;
  updated_at?: string;
  shop_name?: string;
  shop_code?: string;
}

export interface OrderFileItem {
  id: number;
  original_filename: string;
  page_count: number;
  deleted_at?: string;
}

export interface ShopOrder {
  id: number;
  order_code: string;
  customer_name?: string;
  customer_phone?: string;
  files?: OrderFileItem[];
  total_pages: number;
  billed_pages: number;
  copies: number;
  color_mode: string;
  duplex_mode: string;
  paper_size: string;
  orientation?: string;
  calculated_amount: number;
  payment_method: PaymentMethod;
  payment_status: string;
  upi_utr?: string | null;
  print_status: PrintStatus;
  hold_reason?: string | null;
  printer_assigned?: string;
  created_at: string;
}

export interface ShopProfile {
  allow_color?: number;
  allow_duplex?: number;
  allow_a3?: number;
  allow_a5?: number;
  allow_a6?: number;
  allow_a7?: number;
  allow_letter?: number;
  allow_legal?: number;

  id: number;
  shop_code: string;
  shop_slug?: string;
  shop_name: string;
  owner_name: string;
  mobile: string;
  city?: string;
  status: string;
  rate_bw: number;
  rate_color: number;
  duplex_discount: number;
  a3_multiplier: number;
  upi_id?: string;
  upi_display_name?: string;
  expires_at?: string;
  machine_id?: string | null;
  printer_name?: string;
  printer_status?: string;
  printer_message?: string;
  agent_last_seen?: string;
  isFreeTier?: boolean;
}

export interface MembershipConfig {
  success: boolean;
  monthlyFeeInr: number;
  durationDays: number;
  razorpayEnabled: boolean;
  upiEnabled: boolean;
  platformUpiId: string;
  platformUpiName: string;
  freeShopSlug: string;
}

export interface FreeShopCodeRow {
  digest: string;
  code?: string;
  code_hint: string;
  week_key?: string;
  is_auto_weekly?: number;
  mobile: string;
  grant_days: number;
  expires_at: string;
  redeemed_at?: string | null;
  created_at?: string;
  redeemed_shop_code?: string | null;
  redeemed_shop_name?: string | null;
}

export interface WeeklyFreeCodeInfo {
  code: string;
  codeHint: string;
  weekKey: string;
  weekLabel: string;
  grantDays: number;
  expiresAt: string;
  createdAt?: string;
  redeemedAt?: string | null;
  redeemedShopCode?: string | null;
  redeemedShopName?: string | null;
  isRedeemed: boolean;
}

export interface AdminMembershipPayment {
  id: number;
  shop_id: number;
  shop_code: string;
  shop_slug: string;
  shop_name: string;
  mobile: string;
  plan_id: string;
  rzp_order_id: string;
  amount: number;
  payment_method: string;
  upi_utr?: string;
  status: string;
  notes?: string;
  created_at: string;
  verified_at?: string;
}

export interface ShopQrPoster {
  success: boolean;
  shopCode: string;
  shopSlug: string;
  shopName: string;
  upiId?: string;
  printUrl: string;
  qrDataUrl: string;
}

export interface RateAuditEntry {
  id: number;
  changed_by_name?: string;
  old_rate_bw: number;
  old_rate_color: number;
  new_rate_bw: number;
  new_rate_color: number;
  old_duplex_discount?: number;
  new_duplex_discount?: number;
  old_upi_id?: string;
  new_upi_id?: string;
  changed_at: string;
}

export interface StaffMember {
  id: number;
  name: string;
  mobile: string;
  role: string;
  is_active?: number;
  created_at?: string;
}

export interface AdminShop {
  id: number;
  shop_code: string;
  shop_name: string;
  owner_name: string;
  mobile: string;
  city?: string;
  status: string;
  expires_at?: string;
  rate_bw: number;
  rate_color: number;
  upi_id?: string;
  machine_id?: string | null;
  order_count?: number;
  earnings?: number;
  created_at?: string;
}

export interface ReportSummary {
  orders: number;
  pages: number;
  bwPages: number;
  colorPages: number;
  earnings: number;
  byPaymentMethod?: Record<string, number>;
}

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ??
  (typeof window !== "undefined" &&
  window.location.port === "3000" &&
  (window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1")
    ? "http://127.0.0.1:8000"
    : "");

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export function wsUrl(path: string): string {
  if (typeof window === "undefined") return path;
  if (API_BASE.startsWith("https://") || API_BASE.startsWith("http://")) {
    return `${API_BASE.replace(/^https:/i, "wss:").replace(/^http:/i, "ws:")}${path}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}

const AUTH_EVENT = "arp-auth-change";

export function subscribeAuth(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => callback();
  window.addEventListener(AUTH_EVENT, handler);
  window.addEventListener("storage", handler);
  return () => {
    window.removeEventListener(AUTH_EVENT, handler);
    window.removeEventListener("storage", handler);
  };
}

export function getShopToken(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem("arp_token") ?? "";
}

export function setShopToken(token: string): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem("arp_token", token);
  } else {
    window.localStorage.removeItem("arp_token");
  }
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export function getAdminToken(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem("arp_admin_token") ?? "";
}

export function setAdminToken(token: string): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem("arp_admin_token", token);
  } else {
    window.localStorage.removeItem("arp_admin_token");
  }
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { token?: string } = {}
): Promise<T> {
  const { token, headers, ...rest } = options;
  const mergedHeaders = new Headers(headers);
  if (token) {
    mergedHeaders.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(apiUrl(path), {
    ...rest,
    headers: mergedHeaders,
  });

  const text = await response.text();
  let payload: Record<string, unknown> = {};
  if (text) {
    try {
      payload = JSON.parse(text) as Record<string, unknown>;
    } catch {
      payload = { detail: text };
    }
  }

  if (!response.ok) {
    const detail =
      (typeof payload.detail === "string" && payload.detail) ||
      (typeof payload.error === "string" && payload.error) ||
      `Request failed (HTTP ${response.status})`;
    throw new Error(detail);
  }
  return payload as T;
}

export async function downloadProtectedFile(
  path: string,
  token: string,
  fallbackFilename: string
): Promise<void> {
  const response = await fetch(apiUrl(path), {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    throw new Error(`Export failed (HTTP ${response.status})`);
  }
  const blob = await response.blob();
  const disp = response.headers.get("Content-Disposition") ?? "";
  const match = disp.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] ?? fallbackFilename;
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function formatINR(amount: number | string | null | undefined): string {
  const num = Number(amount ?? 0);
  return `₹${Number.isFinite(num) ? num.toFixed(2) : "0.00"}`;
}
