import { useEffect, useState } from "react";
import { Camera, Loader2, MapPin, UploadCloud, X } from "lucide-react";
import { notifyUpload, requestUploadUrl, uploadFileToPresignedUrl } from "../api/client";
import type { NotifyUploadResponse } from "../types";

interface ReportFogModalProps {
  open: boolean;
  initialCoords: { lat: number; lng: number } | null;
  onClose: () => void;
  onUploadComplete: (result: NotifyUploadResponse) => Promise<void> | void;
}

type UploadStep = "idle" | "presigning" | "uploading_s3" | "scoring_opencv" | "done" | "error";

export function ReportFogModal({
  open,
  initialCoords,
  onClose,
  onUploadComplete,
}: ReportFogModalProps) {
  const [lat, setLat] = useState(28.1289);
  const [lng, setLng] = useState(77.558);
  const [corridorId, setCorridorId] = useState("yamuna_expressway");
  const [file, setFile] = useState<File | null>(null);
  const [step, setStep] = useState<UploadStep>("idle");
  const [result, setResult] = useState<NotifyUploadResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);

  useEffect(() => {
    if (initialCoords) {
      setLat(initialCoords.lat);
      setLng(initialCoords.lng);
    }
  }, [initialCoords]);

  useEffect(() => {
    if (!open) {
      setStep("idle");
      setErrorMsg(null);
      setResult(null);
      setFile(null);
    }
  }, [open]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setErrorMsg("Please select a road or dashcam JPEG/PNG photo.");
      return;
    }
    setErrorMsg(null);
    setResult(null);

    try {
      setStep("presigning");
      const contentType = file.type || "image/jpeg";
      const presign = await requestUploadUrl(lat, lng, corridorId, contentType);

      setStep("uploading_s3");
      await uploadFileToPresignedUrl(presign.upload_url, file);

      setStep("scoring_opencv");
      const processed = await notifyUpload({
        s3_key: presign.s3_key,
        lat,
        lng,
        corridor_id: corridorId,
        report_id: presign.report_id,
        s3_bucket: presign.s3_bucket,
      });

      await onUploadComplete(processed);
      setResult(processed);
      setStep("done");
    } catch {
      setStep("error");
      setErrorMsg("We couldn't add your report. Please try again.");
    }
  };

  const isAnalyzing = step === "presigning" || step === "uploading_s3" || step === "scoring_opencv";

  const handleReportAnother = () => {
    setFile(null);
    setResult(null);
    setErrorMsg(null);
    setStep("idle");
    setFileInputKey((key) => key + 1);
  };

  return (
    <div className="pointer-events-auto fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-xs">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-rose-600 text-white">
              <Camera className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">Report Road Fog</h2>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-[10px] font-medium text-slate-400">
                Latitude
              </label>
              <input
                type="number"
                step="0.0001"
                value={lat}
                onChange={(e) => setLat(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600"
              />
            </div>
            <div>
              <label className="mb-1 block text-[10px] font-medium text-slate-400">
                Longitude
              </label>
              <input
                type="number"
                step="0.0001"
                value={lng}
                onChange={(e) => setLng(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600"
              />
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => {
                setLat(28.1289);
                setLng(77.558);
                setCorridorId("yamuna_expressway");
              }}
              className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-rose-50 hover:text-rose-700"
            >
              <MapPin className="h-3 w-3" />
              Yamuna Expy (Jewar)
            </button>
            <button
              type="button"
              onClick={() => {
                setLat(27.891);
                setLng(77.372);
                setCorridorId("nh19_mathura_road");
              }}
              className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-emerald-50 hover:text-emerald-700"
            >
              <MapPin className="h-3 w-3" />
              NH-19 (Hodal)
            </button>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold text-slate-600">
              Road photo (JPEG or PNG)
            </label>
            <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 px-4 py-5 hover:border-blue-400 hover:bg-blue-50/40 transition">
              <UploadCloud className="h-6 w-6 text-blue-600" />
              <span className="mt-1.5 text-xs font-semibold text-slate-700">
                {file ? file.name : "Choose a road photo"}
              </span>
              <input
                key={fileInputKey}
                type="file"
                accept="image/jpeg,image/png"
                className="hidden"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>

          {isAnalyzing && (
            <div role="status" className="flex items-center justify-center gap-2 rounded-xl bg-slate-50 px-4 py-3 text-xs font-semibold text-slate-700">
              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
              Analyzing fog density...
            </div>
          )}

          {errorMsg && (
            <div className="rounded-xl bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700 border border-rose-200">
              {errorMsg}
            </div>
          )}

          {result && (
            <div role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm">
              <div className="font-bold text-emerald-900">Fog Report Successfully Added!</div>
              <p className="mt-1 text-xs text-emerald-800">
                Visibility: {result.visibility_meters}m ({result.severity.charAt(0) + result.severity.slice(1).toLowerCase()}). The map has been updated.
              </p>
            </div>
          )}
          <div className="flex items-center justify-end gap-2 pt-1">
            {result ? (
              <>
                <button type="button" onClick={handleReportAnother}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                  Report Another
                </button>
                <button type="button" onClick={onClose}
                  className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-emerald-700">
                  Done
                </button>
              </>
            ) : (
              <>
                <button type="button" onClick={onClose}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                  Cancel
                </button>
                <button type="submit" disabled={isAnalyzing}
                  className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-rose-700 disabled:opacity-60">
                  Analyze & Report Fog
                </button>
              </>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}
