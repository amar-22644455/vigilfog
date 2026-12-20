import { useEffect, useMemo, useState } from "react";
import {
  CircleMarker,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
  useMapEvents,
} from "react-leaflet";
import L from "leaflet";
import type { AnalyzedRoute, FogMarker, PlaceOption } from "../types";

interface GoogleStyleMapProps {
  routes: AnalyzedRoute[];
  selectedRouteId: string;
  onSelectRoute: (routeId: string) => void;
  markers: FogMarker[];
  origin: PlaceOption;
  destination: PlaceOption;
  darkMode: boolean;
  droppedPin: { lat: number; lng: number } | null;
  onMapClick: (lat: number, lng: number) => void;
  onReportFromPin: (lat: number, lng: number) => void;
  onSelectGeohash?: (geohash6: string) => void;
}

function createPinIcon(label: string, bgColor: string) {
  return L.divIcon({
    className: "",
    html: `<div style="width:28px;height:28px;border-radius:9999px;background:${bgColor};color:#fff;font-weight:700;font-size:12px;display:flex;align-items:center;justify-content:center;border:2.5px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,0.35);">${label}</div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  });
}

function MapBoundsController({
  routes,
  origin,
  destination,
}: {
  routes: AnalyzedRoute[];
  origin: PlaceOption;
  destination: PlaceOption;
}) {
  const map = useMap();

  useEffect(() => {
    const allPoints: [number, number][] = [];
    for (const r of routes) {
      for (const c of r.coords) {
        allPoints.push(c);
      }
    }
    if (allPoints.length >= 2) {
      const bounds = L.latLngBounds(allPoints);
      map.fitBounds(bounds, { paddingTopLeft: [410, 60], paddingBottomRight: [80, 110] });
    } else {
      const bounds = L.latLngBounds([
        [origin.lat, origin.lng],
        [destination.lat, destination.lng],
      ]);
      map.fitBounds(bounds, { padding: [80, 80] });
    }
  }, [map, routes, origin.lat, origin.lng, destination.lat, destination.lng]);

  return null;
}

function MapClickListener({ onMapClick }: { onMapClick: (lat: number, lng: number) => void }) {
  useMapEvents({
    click(e) {
      onMapClick(Number(e.latlng.lat.toFixed(5)), Number(e.latlng.lng.toFixed(5)));
    },
  });
  return null;
}

export function GoogleStyleMap({
  routes,
  selectedRouteId,
  onSelectRoute,
  markers,
  origin,
  destination,
  darkMode,
  droppedPin,
  onMapClick,
  onReportFromPin,
  onSelectGeohash,
}: GoogleStyleMapProps) {
  const originIcon = useMemo(() => createPinIcon("A", "#10B981"), []);
  const destIcon = useMemo(() => createPinIcon("B", "#EF4444"), []);
  const dropIcon = useMemo(() => createPinIcon("+", "#6366F1"), []);
  const [highlightedGeohash, setHighlightedGeohash] = useState<string | null>(null);

  const sortedRoutes = useMemo(() => {
    return [...routes].sort((a, b) => {
      if (a.route_id === selectedRouteId) return 1;
      if (b.route_id === selectedRouteId) return -1;
      return 0;
    });
  }, [routes, selectedRouteId]);

  return (
    <div className="relative h-full w-full">
      <MapContainer
        center={[27.85, 77.65]}
        zoom={9}
        zoomControl={false}
        className="h-full w-full z-0"
      >
        <TileLayer
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          className={darkMode ? "vigilfog-dark-tiles" : ""}
          maxZoom={19}
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        />

        <MapBoundsController routes={routes} origin={origin} destination={destination} />
        <MapClickListener onMapClick={onMapClick} />

        {/* Candidate Routes: inactive routes rendered first, selected route on top */}
        {sortedRoutes.map((route) => {
          const isSelected = route.route_id === selectedRouteId;
          if (!isSelected) {
            return (
              <div key={`alt-${route.route_id}`}>
                {route.segments.map((seg, sIdx) => <Polyline key={`${route.route_id}-seg-${sIdx}`} positions={seg.coords}
                  pathOptions={{ color: seg.segment_color, weight: 5, opacity: 0.55, lineCap: "round", lineJoin: "round" }}
                  eventHandlers={{ click: () => onSelectRoute(route.route_id) }} />)}
              </div>
            );
          }

          return (
            <div key={`sel-${route.route_id}`}>
              {/* Outer casing for crisp Google Maps road border */}
              <Polyline
                positions={route.coords}
                pathOptions={{
                  color: darkMode ? "#0F172A" : "#FFFFFF",
                  weight: 10,
                  opacity: 0.9,
                }}
              />
              {route.segments.map((seg, sIdx) => (
                <Polyline
                  key={`${route.route_id}-seg-${sIdx}`}
                  positions={seg.coords}
                  pathOptions={{
                    color: seg.segment_color,
                    weight: seg.geohash6 && highlightedGeohash === seg.geohash6 ? 10 : 7,
                    opacity: 0.95,
                    lineCap: "round",
                    lineJoin: "round",
                  }}
                >
                  <Popup>
                    <div className="text-xs leading-snug">
                      <div className="font-semibold text-slate-900">{route.name}</div>
                      <div className="mt-1">
                        Status:{" "}
                        <span className="font-semibold" style={{ color: seg.segment_color }}>
                          {seg.severity.replace("_", " ")}
                        </span>
                      </div>
                      <div>Segment Visibility: {seg.visibility_meters} m</div>
                      <div>Fog Score: {seg.fog_score.toFixed(2)}</div>
                      <div>Report Count: {seg.report_count}</div>
                      <div>Confidence: {seg.confidence_label}</div>
                    </div>
                  </Popup>
                </Polyline>
              ))}
            </div>
          );
        })}

        {/* Hazard strokes sit above overlapping clear corridors so the danger remains visible. */}
        {routes.flatMap((route) => route.segments
          .filter((segment) => segment.severity === "HAZARDOUS")
          .map((segment, index) => (
            <Polyline
              key={`hazard-top-${route.route_id}-${index}`}
              positions={segment.coords}
              pathOptions={{ color: segment.segment_color, weight: route.route_id === selectedRouteId ? 7 : 6, opacity: 1, lineCap: "round", lineJoin: "round" }}
              eventHandlers={{ click: () => onSelectRoute(route.route_id) }}
            />
          )))}

        {/* Origin & Destination Markers */}
        <Marker position={[origin.lat, origin.lng]} icon={originIcon}>
          <Popup>
            <div className="text-xs font-medium">Origin: {origin.label}</div>
          </Popup>
        </Marker>
        <Marker position={[destination.lat, destination.lng]} icon={destIcon}>
          <Popup>
            <div className="text-xs font-medium">Destination: {destination.label}</div>
          </Popup>
        </Marker>

        {/* Active Geohash6 Fog Report Markers */}
        {markers.map((m) => {
          const color = m.segment_color;
          const isHazard = m.current_severity === "HAZARDOUS";
          return (
            <CircleMarker
              key={m.report_id}
              center={[m.lat, m.lng]}
              radius={isHazard ? 11 : 8}
              pathOptions={{
                color: "#FFFFFF",
                weight: 2,
                fillColor: color,
                fillOpacity: 0.92,
              }}
              eventHandlers={{ click: () => {
                setHighlightedGeohash(m.geohash6);
                onSelectGeohash?.(m.geohash6);
                const matchingRoute = routes.find((route) =>
                  route.segments.some((segment) => segment.geohash6 === m.geohash6) ||
                  route.matched_geohashes.includes(m.geohash6),
                );
                if (matchingRoute) onSelectRoute(matchingRoute.route_id);
              } }}
            >
              <Popup>
                <div className="min-w-[190px] text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">Geohash {m.geohash6}</span>
                    <span
                      className="rounded px-1.5 py-0.5 text-[10px] font-bold text-white"
                      style={{ backgroundColor: color }}
                    >
                      {m.current_severity}
                    </span>
                  </div>
                  <div className="text-slate-700">
                    Visibility: <strong>{m.current_visibility_meters}m</strong> (raw{" "}
                    {m.visibility_meters}m)
                  </div>
                  <div className="text-slate-700">
                    OpenCV Fog Score: <strong>{m.fog_score.toFixed(2)}</strong> · Current: {m.current_fog_score.toFixed(2)}
                  </div>
                  <div className="text-slate-700">
                    Reports: <strong>{m.report_count}</strong> · {m.confidence_label}
                  </div>
                  <div className="text-slate-500">
                    Age: {m.age_minutes}m · TTL expires in {m.ttl_remaining_min}m
                  </div>
                </div>
              </Popup>
            </CircleMarker>
          );
        })}

        {/* Dropped Pin on Map Click */}
        {droppedPin && (
          <Marker position={[droppedPin.lat, droppedPin.lng]} icon={dropIcon}>
            <Popup>
              <div className="space-y-2 text-xs">
                <div className="font-semibold text-slate-900">
                  Selected Pin ({droppedPin.lat.toFixed(4)}, {droppedPin.lng.toFixed(4)})
                </div>
                <button
                  type="button"
                  onClick={() => onReportFromPin(droppedPin.lat, droppedPin.lng)}
                  className="w-full rounded-md bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-700"
                >
                  Report Fog Here
                </button>
              </div>
            </Popup>
          </Marker>
        )}
      </MapContainer>
    </div>
  );
}
