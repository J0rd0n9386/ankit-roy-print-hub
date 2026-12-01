import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const STATUS_STYLE: Record<string, string> = {
  COMPLETED: "border-emerald-200 bg-emerald-50 text-emerald-700",
  PRINTING: "border-sky-200 bg-sky-50 text-sky-700",
  QUEUED: "border-amber-200 bg-amber-50 text-amber-800",
  PAYMENT_PENDING: "border-orange-200 bg-orange-50 text-orange-800",
  PENDING: "border-orange-200 bg-orange-50 text-orange-800",
  VERIFIED: "border-emerald-200 bg-emerald-50 text-emerald-700",
  PAID: "border-emerald-200 bg-emerald-50 text-emerald-700",
  ON_HOLD: "border-rose-200 bg-rose-50 text-rose-700",
  FAILED: "border-red-300 bg-red-50 text-red-800",
  CANCELLED: "border-slate-200 bg-slate-100 text-slate-600",
  ACTIVE: "border-emerald-200 bg-emerald-50 text-emerald-700",
  READY: "border-emerald-200 bg-emerald-50 text-emerald-700",
  PAPER_OUT: "border-rose-200 bg-rose-50 text-rose-700",
  OFFLINE: "border-red-200 bg-red-50 text-red-700",
  UNKNOWN: "border-slate-200 bg-slate-100 text-slate-600",
  OFF: "border-red-200 bg-red-50 text-red-700",
};

export function StatusBadge({
  status,
  className,
}: {
  status?: string | null;
  className?: string;
}) {
  const key = (status ?? "UNKNOWN").toUpperCase();
  return (
    <Badge
      variant="outline"
      className={cn(
        "font-mono text-[11px] font-semibold tracking-wide",
        STATUS_STYLE[key] ?? "border-slate-200 bg-slate-50 text-slate-700",
        className
      )}
    >
      {key}
    </Badge>
  );
}
