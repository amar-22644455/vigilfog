import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Clock,
  Eye,
  Gauge,
  MapPin,
  Navigation,
  Search,
  Sparkles,
} from "lucide-react";
import { geocodePlace } from "../api/client";
import type { AIAdvisory, AnalyzedRoute, PlaceOption } from "../types";

interface SearchRouteCardProps {
  origin: PlaceOption;
  destination: PlaceOption;
  onOriginChange: (place: PlaceOption) => void;
  onDestinationChange: (place: PlaceOption) => void;
  onSearchRoutes: (orig?: PlaceOption, dest?: PlaceOption) => void;
  routes: AnalyzedRoute[];
  selectedRouteId: string;
  onSelectRoute: (routeId: string) => void;
  advisory: AIAdvisory | null;
  onOpenReasoning: () => void;
  loading: boolean;
}

const PRESET_TRIPS: { label: string; origin: PlaceOption; destination: PlaceOption }[] = [
  {
    label: "Greater Noida → Agra",
    origin: { label: "Greater Noida", lat: 28.4744, lng: 77.504 },
    destination: { label: "Agra", lat: 27.1767, lng: 78.0081 },
  },
  {
    label: "Delhi → Mathura",
    origin: { label: "Delhi", lat: 28.6139, lng: 77.209 },
    destination: { label: "Mathura", lat: 27.4924, lng: 77.6737 },
  },
];

function formatEta(minutes: number): string {
  const total = Math.max(0, Math.round(minutes));
  const hours = Math.floor(total / 60);
  const mins = total % 60;
  return hours ? `${hours}h${String(mins).padStart(2, "0")}m` : `${mins}m`;
}

export function SearchRouteCard({
  origin,
  destination,
  onOriginChange,
  onDestinationChange,
  onSearchRoutes,
  routes,
  selectedRouteId,
  onSelectRoute,
  advisory,
  onOpenReasoning,
  loading,
}: SearchRouteCardProps) {
  const [fromText, setFromText] = useState(origin.label);
  const [toText, setToText] = useState(destination.label);
  const [fromSuggestions, setFromSuggestions] = useState<PlaceOption[]>([]);
  const [toSuggestions, setToSuggestions] = useState<PlaceOption[]>([]);
  const [activeField, setActiveField] = useState<"from" | "to" | null>(null);

  useEffect(() => {
    setFromText(origin.label);
  }, [origin.label]);

  useEffect(() => {
    setToText(destination.label);
  }, [destination.label]);

  useEffect(() => {
    if (activeField !== "from") return;
    const handle = window.setTimeout(async () => {
      try {
        const res = await geocodePlace(fromText);
        setFromSuggestions(res);
      } catch {
        setFromSuggestions([]);
      }
    }, 220);
    return () => window.clearTimeout(handle);
  }, [fromText, activeField]);

  useEffect(() => {
    if (activeField !== "to") return;
    const handle = window.setTimeout(async () => {
      try {
        const res = await geocodePlace(toText);
        setToSuggestions(res);
      } catch {
        setToSuggestions([]);
      }
    }, 220);
    return () => window.clearTimeout(handle);
  }, [toText, activeField]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setActiveField(null);
    onSearchRoutes();
  };

  return (
    <div className="pointer-events-auto flex max-h-[calc(100vh-2rem)] w-[380px] max-w-[calc(100vw-2rem)] flex-col rounded-2xl bg-white/95 shadow-gmaps backdrop-blur-md border border-slate-200/80">
      {/* Header Brand + Search Inputs */}
      <div className="p-4 pb-3 border-b border-slate-100">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm">
              <Navigation className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-slate-900">VigilFog</h1>
              <p className="text-[11px] text-slate-500">Live Fog-Aware Navigation</p>
            </div>
          </div>
          <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-700 border border-emerald-200">
            AWS LocalStack
          </span>
        </div>

        <form onSubmit={handleSubmit} className="space-y-2">
          <div className="relative">
            <MapPin className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-emerald-600" />
            <input
              type="text"
              value={fromText}
              onFocus={() => setActiveField("from")}
              onChange={(e) => setFromText(e.target.value)}
              placeholder="From (Origin)"
              className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-xs font-medium text-slate-800 outline-none focus:border-blue-500 focus:bg-white"
            />
            {activeField === "from" && fromSuggestions.length > 0 && (
              <div className="absolute left-0 right-0 top-10 z-30 max-h-44 overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-lg">
                {fromSuggestions.map((p, idx) => (
                  <button
                    key={`${p.label}-${idx}`}
                    type="button"
                    onClick={() => {
                      onOriginChange(p);
                      setFromText(p.label);
                      setActiveField(null);
                    }}
                    className="block w-full px-3 py-2 text-left text-xs hover:bg-blue-50"
                  >
                    <div className="font-semibold text-slate-800">{p.label}</div>
                    {p.display_name && (
                      <div className="truncate text-[10px] text-slate-500">{p.display_name}</div>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="relative">
            <MapPin className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-rose-500" />
            <input
              type="text"
              value={toText}
              onFocus={() => setActiveField("to")}
              onChange={(e) => setToText(e.target.value)}
              placeholder="To (Destination)"
              className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-xs font-medium text-slate-800 outline-none focus:border-blue-500 focus:bg-white"
            />
            {activeField === "to" && toSuggestions.length > 0 && (
              <div className="absolute left-0 right-0 top-10 z-30 max-h-44 overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-lg">
                {toSuggestions.map((p, idx) => (
                  <button
                    key={`${p.label}-${idx}`}
                    type="button"
                    onClick={() => {
                      onDestinationChange(p);
                      setToText(p.label);
                      setActiveField(null);
                    }}
                    className="block w-full px-3 py-2 text-left text-xs hover:bg-blue-50"
                  >
                    <div className="font-semibold text-slate-800">{p.label}</div>
                    {p.display_name && (
                      <div className="truncate text-[10px] text-slate-500">{p.display_name}</div>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Preset Corridor Chips + Find Safe Route CTA */}
          <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
            {PRESET_TRIPS.map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => {
                  onOriginChange(preset.origin);
                  onDestinationChange(preset.destination);
                  setFromText(preset.origin.label);
                  setToText(preset.destination.label);
                  setActiveField(null);
                  onSearchRoutes(preset.origin, preset.destination);
                }}
                className="rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-blue-50 hover:text-blue-700 transition"
              >
                {preset.label}
              </button>
            ))}
          </div>

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-60 transition"
          >
            <Search className="h-3.5 w-3.5" />
            {loading ? "Analyzing Live Fog Cells..." : "Find Safe Route"}
          </button>
        </form>
      </div>

      {/* Route Cards + Proactive Auto-Pilot AI Badge */}
      <div className="thin-scrollbar flex-1 overflow-y-auto p-3 space-y-2.5">
        {routes.map((route) => {
          const isSelected = route.route_id === selectedRouteId;
          const isRecommended = route.tag === "RECOMMENDED_CLEAR_CORRIDOR";
          const isGoogleDefault = route.tag === "SHORTEST_GOOGLE_DEFAULT";
          const hasHazard = route.hazard_pocket_count > 0;
          const reportCount = route.report_count ?? 0;
          const hasReportedFog = reportCount > 0 && route.max_fog_score >= 0.35;

          return (
            <div
              key={route.route_id}
              role="button"
              tabIndex={0}
              onClick={() => onSelectRoute(route.route_id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") onSelectRoute(route.route_id);
              }}
              className={`cursor-pointer rounded-xl border p-3 transition ${
                isSelected
                  ? "border-blue-500 bg-blue-50/40 ring-2 ring-blue-500/20"
                  : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/70"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs font-bold text-slate-900">{route.name}</span>
                    {isRecommended && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                        <CheckCircle2 className="h-3 w-3" />
                        Safest
                      </span>
                    )}
                    {isGoogleDefault && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-800">
                        Google Default
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {route.distance_km} km
                  </p>
                </div>

                {/* Crossed-out Normal ETA vs Fog-Adjusted ETA */}
                <div className="text-right shrink-0">
                  <div className="flex items-baseline justify-end gap-1.5">
                    <span className="text-[11px] text-slate-400 line-through">
                      {formatEta(route.normal_eta_min)}
                    </span>
                    <span
                      className={`text-sm font-extrabold ${
                        hasHazard ? "text-rose-600" : "text-emerald-700"
                      }`}
                    >
                      {formatEta(route.fog_adjusted_eta_min)}
                    </span>
                  </div>
                  <div className="flex items-center justify-end gap-0.5 text-[10px] text-slate-500">
                    <Clock className="h-2.5 w-2.5" />
                    Fog ETA
                  </div>
                </div>
              </div>

              {/* Metrics Row */}
              <div className="mt-2.5 grid grid-cols-3 gap-1.5 rounded-lg bg-slate-100/80 px-2 py-1.5 text-[11px]">
                <div className="flex items-center gap-1 text-slate-700">
                  <Eye className="h-3 w-3 text-blue-600 shrink-0" />
                  <span className="font-semibold">{route.min_visibility_m}m</span>
                </div>
                <div className="flex items-center gap-1 text-slate-700">
                  <Gauge className="h-3 w-3 text-indigo-600 shrink-0" />
                  <span className="font-semibold">{route.safe_speed_kmh} km/h</span>
                </div>
                <div className={`flex items-center justify-end gap-1 rounded-full px-1.5 py-0.5 ${hasReportedFog ? reportCount >= 3 ? "bg-rose-100" : "bg-amber-100" : "bg-emerald-50"}`}>
                  <AlertTriangle
                    className={`h-3 w-3 shrink-0 ${
                      hasReportedFog ? reportCount >= 3 ? "text-rose-600" : "text-amber-600" : "text-emerald-600"
                    }`}
                  />
                  <span
                    className={`font-semibold ${
                      hasReportedFog ? reportCount >= 3 ? "text-rose-700" : "text-amber-700" : "text-emerald-700"
                    }`}
                  >
                    {hasReportedFog
                      ? reportCount >= 3
                        ? `Confirmed Fog (${reportCount} reports)`
                        : `Unconfirmed Haze (${reportCount} ${reportCount === 1 ? "report" : "reports"})`
                      : "Clear"}
                  </span>
                </div>
              </div>

              {/* Auto-Pilot Proactive AI Badge (Zero-Friction, Attached to Recommended Route) */}
              {isRecommended && advisory && (
                <div className="mt-2.5 rounded-xl border border-emerald-200/90 bg-gradient-to-r from-emerald-50 via-teal-50 to-indigo-50 p-2.5 shadow-sm">
                  <div className="flex items-start gap-2">
                    <div className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-emerald-600 text-white">
                      <Bot className="h-3.5 w-3.5" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-[11px] font-semibold leading-snug text-slate-800">
                        {advisory.one_line_badge}
                      </p>
                      <div className="mt-1.5 flex items-center justify-between">
                        <span className="inline-flex items-center gap-1 text-[10px] font-medium text-indigo-700">
                          <Sparkles className="h-2.5 w-2.5" />
                          Auto-Pilot Strands ({advisory.tool_trace.length} tools)
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenReasoning();
                          }}
                          className="inline-flex items-center gap-1 rounded-md bg-white/90 px-2 py-0.5 text-[11px] font-bold text-indigo-700 shadow-sm ring-1 ring-indigo-200 hover:bg-indigo-600 hover:text-white transition"
                        >
                          View AI Reasoning
                          <ArrowRight className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
