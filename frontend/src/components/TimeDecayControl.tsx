import { Clock } from "lucide-react";

interface TimeDecayControlProps {
  offsetMinutes: number;
  onChangeOffset: (minutes: number) => void;
}

const PRESETS = [
  { label: "Now", value: 0 },
  { label: "+90m (T½)", value: 90 },
  { label: "+3h", value: 180 },
  { label: "+6h TTL", value: 360 },
];

export function TimeDecayControl({ offsetMinutes, onChangeOffset }: TimeDecayControlProps) {
  return (
    <div className="pointer-events-auto flex flex-col gap-1.5 rounded-2xl border border-slate-200/90 bg-white/95 px-4 py-2.5 shadow-gmaps backdrop-blur-md w-[360px] max-w-[calc(100vw-2rem)]">
      <div className="flex items-center justify-between text-xs">
        <div className="flex items-center gap-1.5 font-bold text-slate-800">
          <Clock className="h-3.5 w-3.5 text-blue-600" />
          <span>Time-Decay Simulator</span>
        </div>
        <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-bold text-blue-700">
          +{offsetMinutes}m {offsetMinutes >= 360 ? "(TTL Expired)" : ""}
        </span>
      </div>

      <input
        type="range"
        min={0}
        max={360}
        step={15}
        value={offsetMinutes}
        onChange={(e) => onChangeOffset(Number(e.target.value))}
        className="h-1.5 w-full cursor-pointer accent-blue-600"
        aria-label="Time decay offset minutes"
      />

      <div className="flex items-center justify-between gap-1">
        {PRESETS.map((p) => (
          <button
            key={p.value}
            type="button"
            onClick={() => onChangeOffset(p.value)}
            className={`rounded-lg px-2 py-0.5 text-[10px] font-semibold transition ${
              offsetMinutes === p.value
                ? "bg-blue-600 text-white"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            {p.label}
          </button>
        ))}
      </div>
    </div>
  );
}
