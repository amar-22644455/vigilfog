export type FogSeverity = "CLEAR" | "MODERATE" | "HAZARDOUS" | "DEFAULT_CLEAR";

export type RouteTag =
  | "RECOMMENDED_CLEAR_CORRIDOR"
  | "SHORTEST_GOOGLE_DEFAULT"
  | "ALTERNATE_CORRIDOR";

export interface PlaceOption {
  id?: string;
  label: string;
  display_name?: string;
  lat: number;
  lng: number;
}

export interface RouteSegment {
  coords: [number, number][];
  segment_color: string;
  color?: string;
  severity: FogSeverity;
  fog_score: number;
  visibility_meters: number;
  geohash6?: string | null;
  confidence_label: string;
  report_count: number;
}

export interface AnalyzedRoute {
  route_id: string;
  corridor_id: string;
  name: string;
  summary: string;
  distance_km: number;
  normal_eta_min: number;
  fog_adjusted_eta_min: number;
  eta_penalty_min: number;
  min_visibility_m: number;
  max_fog_score: number;
  avg_fog_score: number;
  safe_speed_kmh: number;
  hazard_pocket_count: number;
  moderate_pocket_count: number;
  geohash_count: number;
  report_count: number;
  matched_geohashes: string[];
  coords: [number, number][];
  segments: RouteSegment[];
  tag: RouteTag;
}

export interface FogMetrics {
  dark_channel_mean: number;
  contrast_std: number;
  laplacian_var: number;
  contrast_loss?: number;
  edge_loss?: number;
}

export interface FogMarker {
  report_id: string;
  lat: number;
  lng: number;
  geohash6: string;
  corridor_id: string;
  fog_score: number;
  visibility_meters: number;
  severity: FogSeverity;
  current_fog_score: number;
  current_visibility_meters: number;
  current_severity: FogSeverity;
  age_minutes: number;
  ttl_remaining_min: number;
  timestamp_iso: string;
  created_epoch: number;
  expires_at: number;
  metrics: FogMetrics;
  segment_color: string;
  confidence_label: string;
  report_count: number;
}

export interface ToolTraceEntry {
  tool_name: string;
  args: Record<string, unknown>;
  result_summary: string;
  latency_ms: number;
}

export interface AIAdvisory {
  recommended_route_id: string;
  one_line_badge: string;
  detailed_reasoning: string;
  engine: string;
  tool_trace: ToolTraceEntry[];
}

export interface RouteAnalyzeResponse {
  routes: AnalyzedRoute[];
  active_fog_markers: FogMarker[];
  ai_advisory: AIAdvisory;
  offset_minutes: number;
  evaluated_at_epoch: number;
}

export interface UploadUrlResponse {
  upload_url: string;
  s3_key: string;
  s3_bucket: string;
  report_id: string;
  geohash6: string;
  corridor_id: string;
}

export interface NotifyUploadResponse {
  report_id: string;
  geohash6: string;
  corridor_id: string;
  lat: number;
  lng: number;
  s3_bucket: string;
  s3_key: string;
  fog_score: number;
  visibility_meters: number;
  severity: FogSeverity;
  metrics: FogMetrics;
  timestamp_iso: string;
  created_epoch: number;
  expires_at: number;
  sns_message_id: string | null;
}

export interface AdviseResponse {
  question: string;
  answer: string;
  recommended_route_id: string;
  one_line_badge: string;
  detailed_reasoning: string;
  engine: string;
  tool_trace: ToolTraceEntry[];
}

export interface SNSAlert {
  sns_message_id: string;
  topic_arn: string;
  timestamp_iso: string;
  report_id: string;
  geohash6: string;
  corridor_id: string;
  corridor_name?: string;
  lat: number;
  lng: number;
  visibility_meters: number;
  safe_speed_kmh?: number;
  report_count?: number;
  confidence_label?: string;
  fog_score: number;
  severity: FogSeverity;
  message: string;
}
