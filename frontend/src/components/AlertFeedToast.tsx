import { useState } from "react";
import { Bell, ChevronDown, ChevronUp, Moon, RotateCcw, Sun, X } from "lucide-react";
import type { FogSeverity, SNSAlert } from "../types";

interface AlertFeedToastProps {
  alerts: SNSAlert[];
  darkMode: boolean;
  onToggleDark: () => void;
  onResetDemo: () => void;
  resetting: boolean;
}

const CORRIDOR_LABELS: Record<string, string> = {
  yamuna_expressway: "Yamuna Expressway",
  nh19_mathura_road: "NH-19 near Mathura",
  eastern_peripheral: "Eastern Peripheral Expressway",
  custom_pin: "Nearby road",
};

function severityTitle(severity: FogSeverity): string {
  if (severity === "HAZARDOUS") return "Dense Fog Alert";
  if (severity === "MODERATE") return "Moderate Fog Alert";
  return "Clear Road Report";
}

function relativeTime(timestamp: string): string {
  const reportTime = Date.parse(timestamp);
  if (!Number.isFinite(reportTime)) return "Reported recently";
  const minutes = Math.max(0, Math.floor((Date.now() - reportTime) / 60_000));
  if (minutes < 1) return "Reported just now";
  if (minutes < 60) return `Reported ${minutes} ${minutes === 1 ? "min" : "mins"} ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `Reported ${hours} ${hours === 1 ? "hour" : "hours"} ago`;
  const days = Math.floor(hours / 24);
  return `Reported ${days} ${days === 1 ? "day" : "days"} ago`;
}

function safeSpeed(alert: SNSAlert): number {
  if (alert.safe_speed_kmh != null) return alert.safe_speed_kmh;
  if (alert.severity === "HAZARDOUS") return 40;
  if (alert.severity === "MODERATE") return 60;
  return 80;
}

function AlertCard({ alert }: { alert: SNSAlert }) {
  const [showTechnical, setShowTechnical] = useState(false);
  const location = alert.corridor_name || CORRIDOR_LABELS[alert.corridor_id] || "Nearby road";
  const isHazardous = alert.severity === "HAZARDOUS";
  const isModerate = alert.severity === "MODERATE";
  const reportCount = alert.report_count ?? 1;
  const confidenceLabel = alert.confidence_label || (reportCount >= 5 ? "Critical Consensus" : reportCount >= 3 ? "High Confidence" : reportCount === 2 ? "Medium Confidence" : "Low Confidence");

  return (
    <article className={`rounded-xl border p-3 text-xs ${isHazardous ? "border-rose-200 bg-rose-50/70" : isModerate ? "border-amber-200 bg-amber-50/70" : "border-emerald-200 bg-emerald-50/70"}`}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className={`font-bold ${isHazardous ? "text-rose-800" : isModerate ? "text-amber-800" : "text-emerald-800"}`}>
            {severityTitle(alert.severity)}
          </h3>
          <p className="mt-1 font-medium text-slate-700">{location}</p>
        </div>
        <span className="shrink-0 text-[11px] font-bold text-slate-600">{relativeTime(alert.timestamp_iso)}</span>
      </div>
      <p className="mt-2 text-[11px] text-slate-700">
        Visibility: {alert.visibility_meters}m. Safe speed: {safeSpeed(alert)} km/h. Reported by {reportCount} {reportCount === 1 ? "driver" : "drivers"}, {relativeTime(alert.timestamp_iso).replace(/^Reported /, "")}.
      </p>

      <button
        type="button"
        onClick={() => setShowTechnical((visible) => !visible)}
        className="mt-2 inline-flex items-center gap-1 text-[10px] font-medium text-slate-500 hover:text-slate-800"
      >
        {showTechnical ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
        {showTechnical ? "Hide technical details" : "Show technical details"}
      </button>

      {showTechnical && (
        <div className="mt-2 space-y-1.5 border-t border-slate-200/80 pt-2 text-[10px] text-slate-600">
          <div>Geohash6: <span className="font-mono">{alert.geohash6}</span></div>
          <div>OpenCV Fog Score: <span className="font-mono">{alert.fog_score.toFixed(2)}</span></div>
          <div>Confidence: <span className="font-medium">{confidenceLabel}</span></div>
          <div>Report Count: <span className="font-mono">{reportCount}</span></div>
          <div className="break-all">SNS MessageId: <span className="font-mono">{alert.sns_message_id}</span></div>
          <details>
            <summary className="cursor-pointer font-semibold">Raw JSON payload</summary>
            <pre className="mt-1 max-h-40 overflow-auto rounded-lg bg-slate-900 p-2 text-[9px] text-emerald-200">
              {JSON.stringify(alert, null, 2)}
            </pre>
          </details>
        </div>
      )}
    </article>
  );
}

export function AlertFeedToast({
  alerts,
  darkMode,
  onToggleDark,
  onResetDemo,
  resetting,
}: AlertFeedToastProps) {
  const [open, setOpen] = useState(false);

  return (
    <div className="pointer-events-auto relative flex items-center gap-2">
      <button
        type="button"
        onClick={onResetDemo}
        disabled={resetting}
        title="Reset & re-seed LocalStack demo reports"
        className="flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/95 px-3 py-2 text-xs font-semibold text-slate-700 shadow-gmaps backdrop-blur-md hover:bg-slate-50 disabled:opacity-60"
      >
        <RotateCcw className={`h-3.5 w-3.5 ${resetting ? "animate-spin" : ""}`} />
        <span className="hidden sm:inline">Reset Demo</span>
      </button>

      <button
        type="button"
        onClick={onToggleDark}
        title={darkMode ? "Switch to Light Map" : "Switch to Dark Map"}
        className="flex h-9 w-9 items-center justify-center rounded-full border border-slate-200 bg-white/95 text-slate-700 shadow-gmaps backdrop-blur-md hover:bg-slate-50"
      >
        {darkMode ? <Sun className="h-4 w-4 text-amber-500" /> : <Moon className="h-4 w-4" />}
      </button>

      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="relative flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/95 px-3.5 py-2 text-xs font-bold text-slate-800 shadow-gmaps backdrop-blur-md hover:bg-slate-50"
      >
        <Bell className={`h-4 w-4 ${alerts.length > 0 ? "text-rose-600" : "text-slate-600"}`} />
        <span>Road Alerts</span>
        <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold text-white ${alerts.length > 0 ? "bg-rose-600" : "bg-slate-400"}`}>
          {alerts.length}
        </span>
      </button>

      {open && (
        <div className="absolute right-0 top-11 z-40 w-[360px] max-w-[calc(100vw-2rem)] rounded-2xl border border-slate-200 bg-white/95 shadow-2xl backdrop-blur-md">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
            <span className="text-xs font-bold text-slate-900">Recent Road Alerts</span>
            <button type="button" onClick={() => setOpen(false)} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100" aria-label="Close alerts">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="thin-scrollbar max-h-80 overflow-y-auto p-3 space-y-2">
            {alerts.length === 0 ? (
              <p className="py-4 text-center text-xs text-slate-500">No road alerts yet.</p>
            ) : (
              alerts.map((alert, index) => <AlertCard key={`${alert.sns_message_id}-${index}`} alert={alert} />)
            )}
          </div>
        </div>
      )}
    </div>
  );
}
