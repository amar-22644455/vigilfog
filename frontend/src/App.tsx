import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { analyzeRoutes, getAlerts, resetDemoData } from "./api/client";
import { AIReasoningDrawer } from "./components/AIReasoningDrawer";
import { AlertFeedToast } from "./components/AlertFeedToast";
import { GoogleStyleMap } from "./components/GoogleStyleMap";
import { ReportFogModal } from "./components/ReportFogModal";
import { SearchRouteCard } from "./components/SearchRouteCard";
import { TimeDecayControl } from "./components/TimeDecayControl";
import type {
  AIAdvisory,
  AnalyzedRoute,
  FogMarker,
  NotifyUploadResponse,
  PlaceOption,
  SNSAlert,
} from "./types";

const DEFAULT_ORIGIN: PlaceOption = {
  id: "greater_noida",
  label: "Greater Noida",
  lat: 28.4744,
  lng: 77.504,
};

const DEFAULT_DEST: PlaceOption = {
  id: "agra",
  label: "Agra",
  lat: 27.1767,
  lng: 78.0081,
};

export default function App() {
  const [origin, setOrigin] = useState<PlaceOption>(DEFAULT_ORIGIN);
  const [destination, setDestination] = useState<PlaceOption>(DEFAULT_DEST);
  const [offsetMinutes, setOffsetMinutes] = useState(0);

  const [routes, setRoutes] = useState<AnalyzedRoute[]>([]);
  const [selectedRouteId, setSelectedRouteId] = useState("");
  const [markers, setMarkers] = useState<FogMarker[]>([]);
  const [advisory, setAdvisory] = useState<AIAdvisory | null>(null);
  const [alerts, setAlerts] = useState<SNSAlert[]>([]);

  const [loadingRoutes, setLoadingRoutes] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [darkMode, setDarkMode] = useState(false);
  const [reasoningOpen, setReasoningOpen] = useState(false);
  const [reportModalOpen, setReportModalOpen] = useState(false);
  const [droppedPin, setDroppedPin] = useState<{ lat: number; lng: number } | null>(null);
  const [reportCoords, setReportCoords] = useState<{ lat: number; lng: number } | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const refreshAlerts = useCallback(async () => {
    try {
      const list = await getAlerts();
      setAlerts(list);
    } catch {
      // Gateway may not be running during static UI preview
    }
  }, []);

  const runAnalysis = useCallback(
    async (orig: PlaceOption, dest: PlaceOption, offset: number) => {
      setLoadingRoutes(true);
      setErrorBanner(null);
      try {
        const res = await analyzeRoutes(orig, dest, offset);
        setRoutes(res.routes);
        setMarkers(res.active_fog_markers);
        setAdvisory(res.ai_advisory);
        setSelectedRouteId((prev) => {
          const exists = res.routes.some((r) => r.route_id === prev);
          if (exists) return prev;
          return res.ai_advisory.recommended_route_id || res.routes[0]?.route_id || "";
        });
      } catch (err) {
        setErrorBanner(
          err instanceof Error ? err.message : "Could not reach VigilFog API (:8000)"
        );
      } finally {
        setLoadingRoutes(false);
      }
    },
    []
  );

  useEffect(() => {
    runAnalysis(origin, destination, offsetMinutes);
    refreshAlerts();
  }, [origin, destination, offsetMinutes, runAnalysis, refreshAlerts]);

  const handleUploadComplete = async (_result: NotifyUploadResponse) => {
    setDroppedPin(null);
    await Promise.all([
      runAnalysis(origin, destination, offsetMinutes),
      refreshAlerts(),
    ]);
  };

  const handleResetDemo = async () => {
    setResetting(true);
    try {
      await resetDemoData();
      setOffsetMinutes(0);
      await runAnalysis(origin, destination, 0);
      await refreshAlerts();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to reset demo data");
    } finally {
      setResetting(false);
    }
  };

  return (
    <div className="relative h-screen w-screen overflow-hidden bg-slate-100">
      {/* Full-Screen Google Maps-Style Canvas */}
      <GoogleStyleMap
        routes={routes}
        selectedRouteId={selectedRouteId}
        onSelectRoute={setSelectedRouteId}
        markers={markers}
        origin={origin}
        destination={destination}
        darkMode={darkMode}
        droppedPin={droppedPin}
        onMapClick={(lat, lng) => setDroppedPin({ lat, lng })}
        onReportFromPin={(lat, lng) => {
          setReportCoords({ lat, lng });
          setReportModalOpen(true);
        }}
      />

      {/* Floating Overlay Controls */}
      <div className="pointer-events-none fixed inset-0 z-10 flex flex-col justify-between p-4">
        <div className="flex items-start justify-between gap-4">
          <SearchRouteCard
            origin={origin}
            destination={destination}
            onOriginChange={setOrigin}
            onDestinationChange={setDestination}
            onSearchRoutes={(customOrig, customDest) => {
              const o = customOrig ?? origin;
              const d = customDest ?? destination;
              runAnalysis(o, d, offsetMinutes);
            }}
            routes={routes}
            selectedRouteId={selectedRouteId}
            onSelectRoute={setSelectedRouteId}
            advisory={advisory}
            onOpenReasoning={() => setReasoningOpen(true)}
            loading={loadingRoutes}
          />

          <div className="flex flex-col items-end gap-2">
            <AlertFeedToast
              alerts={alerts}
              darkMode={darkMode}
              onToggleDark={() => setDarkMode((v) => !v)}
              onResetDemo={handleResetDemo}
              resetting={resetting}
            />
            {errorBanner && (
              <div className="pointer-events-auto max-w-xs rounded-xl border border-rose-200 bg-rose-50/95 px-3 py-2 text-xs font-medium text-rose-700 shadow-lg">
                {errorBanner}
              </div>
            )}
          </div>
        </div>

        {/* Bottom Floating Time-Decay Slider & + Report Road Fog CTA */}
        <div className="flex items-end justify-between gap-4">
          <div className="hidden lg:block w-[380px]" />

          <TimeDecayControl
            offsetMinutes={offsetMinutes}
            onChangeOffset={setOffsetMinutes}
          />

          <div className="pointer-events-auto">
            <button
              type="button"
              onClick={() => {
                setReportCoords(droppedPin);
                setReportModalOpen(true);
              }}
              className="flex items-center gap-2 rounded-full bg-rose-600 px-5 py-3 text-xs font-bold text-white shadow-xl hover:bg-rose-700 transition"
            >
              <Plus className="h-4 w-4" />
              Report Road Fog
            </button>
          </div>
        </div>
      </div>

      {/* Judge Mode Slide-Over (Hidden by default; opens ONLY on "View AI Reasoning") */}
      <AIReasoningDrawer
        open={reasoningOpen}
        onClose={() => setReasoningOpen(false)}
        advisory={advisory}
        routes={routes}
        offsetMinutes={offsetMinutes}
      />

      {/* Upload Road Fog Photo Modal */}
      <ReportFogModal
        open={reportModalOpen}
        initialCoords={reportCoords}
        onClose={() => setReportModalOpen(false)}
        onUploadComplete={handleUploadComplete}
      />
    </div>
  );
}
