import type {
  AdviseResponse,
  AnalyzedRoute,
  NotifyUploadResponse,
  PlaceOption,
  RouteAnalyzeResponse,
  SNSAlert,
  UploadUrlResponse,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    const errText = await res.text().catch(() => res.statusText);
    throw new Error(`API ${res.status}: ${errText}`);
  }
  return (await res.json()) as T;
}

export async function geocodePlace(query: string): Promise<PlaceOption[]> {
  const data = await jsonFetch<{ results: PlaceOption[] }>(
    `/api/geocode?q=${encodeURIComponent(query)}`
  );
  return data.results;
}

export async function analyzeRoutes(
  origin: PlaceOption,
  destination: PlaceOption,
  offsetMinutes = 0
): Promise<RouteAnalyzeResponse> {
  return jsonFetch<RouteAnalyzeResponse>("/api/routes/analyze", {
    method: "POST",
    body: JSON.stringify({
      origin: { lat: origin.lat, lng: origin.lng, label: origin.label },
      destination: { lat: destination.lat, lng: destination.lng, label: destination.label },
      offset_minutes: offsetMinutes,
    }),
  });
}

export async function requestUploadUrl(
  lat: number,
  lng: number,
  corridorId = "custom_pin",
  contentType = "image/jpeg"
): Promise<UploadUrlResponse> {
  return jsonFetch<UploadUrlResponse>("/api/upload-url", {
    method: "POST",
    body: JSON.stringify({
      lat,
      lng,
      corridor_id: corridorId,
      content_type: contentType,
    }),
  });
}

export async function uploadFileToPresignedUrl(
  uploadUrl: string,
  file: File
): Promise<void> {
  const res = await fetch(uploadUrl, {
    method: "PUT",
    headers: {
      "Content-Type": file.type || "image/jpeg",
    },
    body: file,
  });
  if (!res.ok) {
    throw new Error(`S3 PUT failed with status ${res.status}`);
  }
}

export async function notifyUpload(payload: {
  s3_key: string;
  lat: number;
  lng: number;
  corridor_id: string;
  report_id: string;
  s3_bucket: string;
}): Promise<NotifyUploadResponse> {
  return jsonFetch<NotifyUploadResponse>("/api/notify-upload", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function askAdvisor(
  question: string,
  routes: AnalyzedRoute[],
  offsetMinutes = 0
): Promise<AdviseResponse> {
  return jsonFetch<AdviseResponse>("/api/advise", {
    method: "POST",
    body: JSON.stringify({
      question,
      routes,
      offset_minutes: offsetMinutes,
    }),
  });
}

export async function getAlerts(): Promise<SNSAlert[]> {
  const data = await jsonFetch<{ alerts: SNSAlert[] }>("/api/alerts");
  return data.alerts;
}

export async function resetDemoData(): Promise<{ status: string; seeded_count: number }> {
  return jsonFetch<{ status: string; seeded_count: number }>("/api/demo/reset", {
    method: "POST",
  });
}
