import { useEffect, useMemo, useState } from "react";
import { Crosshair, Map as MapIcon, PencilRuler, RotateCw, Save } from "lucide-react";
import type { Decision, Finding, Plan, Pt } from "../lib/api";
import { ft } from "../lib/ui";
import SatelliteMap, { type Site } from "./SatelliteMap";
import { AUTHORITY_CENTER, SCHEMES } from "../lib/places";

type Props = {
  plan: Plan;
  findings: Finding[];
  numbers: Record<string, number>;
  selected: string | null;
  onSelect: (id: string | null) => void;
  fixedPlan?: Plan | null;
  measurements?: any;
  titleBlock: { id: string; applicant: string; plot: string; pack: string; revision: number; date: string };
  decision?: Decision;
  site?: Site | null;
  siteCheck?: { status: string; detail: string };
  onSaveSite?: (s: Site) => Promise<void>;
  authority?: string;
};

const centroid = (poly: Pt[]): Pt => {
  let a = 0, cx = 0, cy = 0;
  for (let i = 0; i < poly.length - 1; i++) {
    const [x1, y1] = poly[i], [x2, y2] = poly[i + 1];
    const f = x1 * y2 - x2 * y1;
    a += f; cx += (x1 + x2) * f; cy += (y1 + y2) * f;
  }
  if (Math.abs(a) < 1e-9) {
    const n = poly.length;
    return [poly.reduce((s, p) => s + p[0], 0) / n, poly.reduce((s, p) => s + p[1], 0) / n];
  }
  return [cx / (3 * a), cy / (3 * a)];
};

export default function PlanSheet({ plan, findings, numbers, selected, onSelect, fixedPlan, measurements, titleBlock, decision, site, siteCheck, onSaveSite, authority = "LDA" }: Props) {
  const [view, setView] = useState<"drawing" | "satellite">("drawing");
  const [draft, setDraft] = useState<Site | null>(site ?? null);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState("");
  useEffect(() => { setDraft(site ?? null); }, [site?.lat, site?.lng, site?.rotation]);
  const dirty = !!draft && (!site || draft.lat !== site.lat || draft.lng !== site.lng || draft.rotation !== site.rotation);
  const save = async () => {
    if (!draft || !onSaveSite) return;
    setSaving(true);
    try { await onSaveSite(draft); setSavedMsg("Alignment saved to the audit trail"); setTimeout(() => setSavedMsg(""), 3000); } finally { setSaving(false); }
  };
  const levels = useMemo(() => plan.floors.map((f) => f.level).sort(), [plan]);
  const [level, setLevel] = useState(0);
  const [layers, setLayers] = useState({ rooms: true, markup: true, dims: true, fixed: !!fixedPlan });
  useEffect(() => { if (fixedPlan) setLayers((s) => ({ ...s, fixed: true })); }, [!!fixedPlan]);

  const xs = plan.plot.map((p) => p[0]);
  const ys = plan.plot.map((p) => p[1]);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const span = Math.max(maxx - minx, maxy - miny);
  const pad = span * 0.12;
  const vb = { x: minx - pad, y: -(maxy + pad), w: maxx - minx + 2 * pad, h: maxy - miny + 2 * pad + span * 0.04 };
  const fs = span / 34;
  const P = (pts: Pt[]) => pts.map(([x, y]) => `${x},${-y}`).join(" ");

  const floor = plan.floors.find((f) => f.level === level);
  const rooms = plan.rooms.filter((r) => r.level === level);
  const marks = findings.filter((f) => f.status !== "PASS" && f.highlight?.length && (f.level ?? 0) === level);
  const fixedFloor = fixedPlan?.floors.find((f) => f.level === level);

  const frontEdge: Pt[] | undefined = measurements?.front_edge;
  const rearEdge: Pt[] | undefined = measurements?.rear_edge;

  const dim = (edge: Pt[] | undefined, value: number | null | undefined, key: string) => {
    if (!edge || value == null || !floor || value < 0.5) return null;
    const [a, b] = edge;
    const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const L = Math.hypot(dx, dy) || 1;
    let nx = -dy / L, ny = dx / L;
    const c = centroid(plan.plot);
    if ((c[0] - mx) * nx + (c[1] - my) * ny < 0) { nx = -nx; ny = -ny; }
    const off = L * 0.32;
    const sx = mx + (dx / L) * off, sy = my + (dy / L) * off;
    const ex = sx + nx * value, ey = sy + ny * value;
    const t = fs * 0.5;
    return (
      <g key={key} color="#1F4E8C" stroke="currentColor" strokeWidth={1} vectorEffect="non-scaling-stroke">
        <line x1={sx} y1={-sy} x2={ex} y2={-ey} vectorEffect="non-scaling-stroke" />
        <line x1={sx - (dx / L) * t} y1={-(sy - (dy / L) * t)} x2={sx + (dx / L) * t} y2={-(sy + (dy / L) * t)} vectorEffect="non-scaling-stroke" />
        <line x1={ex - (dx / L) * t} y1={-(ey - (dy / L) * t)} x2={ex + (dx / L) * t} y2={-(ey + (dy / L) * t)} vectorEffect="non-scaling-stroke" />
        <text x={(sx + ex) / 2 + (dx / L) * fs * 0.7} y={-((sy + ey) / 2 + (dy / L) * fs * 0.7)} fontSize={fs * 0.95} fill="currentColor" stroke="none" className="narrow" dominantBaseline="middle">
          {ft(value)}
        </text>
      </g>
    );
  };

  const toggle = (k: keyof typeof layers) => setLayers((s) => ({ ...s, [k]: !s[k] }));

  return (
    <div className="panel relative flex flex-col">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-rule px-4 py-2.5 text-xs">
        <div className="flex items-center rounded-[5px] border border-rule bg-film p-0.5" role="group" aria-label="Canvas view">
          <button onClick={() => setView("drawing")} aria-pressed={view === "drawing"} className={`flex items-center gap-1.5 rounded-[4px] px-2.5 py-1 font-semibold ${view === "drawing" ? "bg-kashi text-film" : "text-ink-soft hover:text-ink"}`}><PencilRuler size={13} />Drawing</button>
          <button onClick={() => setView("satellite")} aria-pressed={view === "satellite"} className={`flex items-center gap-1.5 rounded-[4px] px-2.5 py-1 font-semibold ${view === "satellite" ? "bg-kashi text-film" : "text-ink-soft hover:text-ink"}`}><MapIcon size={13} />Satellite</button>
        </div>
        {view === "drawing" && <div className="flex items-center gap-1" role="group" aria-label="Floor level">
          {levels.map((l) => (
            <button key={l} onClick={() => setLevel(l)} className={`rounded-[2px] px-2 py-1 font-semibold ${level === l ? "bg-kashi text-film" : "text-ink-soft hover:bg-film"}`}>
              {l === 0 ? "Ground floor" : `Floor ${l}`}
            </button>
          ))}
        </div>}
        {view === "drawing" && <div className="ml-auto flex flex-wrap items-center gap-3 text-ink-soft">
          {([["rooms", "Rooms"], ["dims", "Dimensions"], ["markup", "Examiner markup"]] as const).map(([k, label]) => (
            <label key={k} className="flex cursor-pointer items-center gap-1.5">
              <input type="checkbox" checked={layers[k]} onChange={() => toggle(k)} className="accent-[#1F4E8C]" /> {label}
            </label>
          ))}
          {fixedPlan && (
            <label className="flex cursor-pointer items-center gap-1.5 font-semibold text-stamp">
              <input type="checkbox" checked={layers.fixed} onChange={() => toggle("fixed")} className="accent-[#2EC4B6]" /> Suggested fix
            </label>
          )}
        </div>}
        {view === "satellite" && (
          <div className="ml-auto flex flex-wrap items-center gap-3 text-ink-soft">
            <select aria-label="Place the plot in a scheme" className="field w-auto py-1 text-xs" value="" onChange={(e) => {
              const sc = SCHEMES.find((x) => x.name === e.target.value);
              if (sc) setDraft({ lat: sc.lat, lng: sc.lng, rotation: draft?.rotation ?? 0 });
            }}>
              <option value="" disabled>{draft ? "Move to a scheme" : "Place in a scheme"}</option>
              {SCHEMES.map((x) => <option key={x.name} value={x.name}>{x.name}</option>)}
            </select>
            {draft ? (
              <>
                <label className="flex items-center gap-2"><RotateCw size={13} />Rotate drawing
                  <input type="range" min={0} max={359} value={Math.round(draft.rotation)} onChange={(e) => setDraft({ ...draft, rotation: +e.target.value })} className="w-32 accent-[#2EC4B6]" aria-label="Rotate drawing on the map" />
                  <span className="w-9 text-ink">{Math.round(draft.rotation)}°</span>
                </label>
                {onSaveSite && <button onClick={save} disabled={!dirty || saving} className="btn-ink px-2.5 py-1 text-xs"><Save size={13} />Save alignment</button>}
              </>
            ) : <span className="flex items-center gap-1.5 text-ochre"><Crosshair size={13} />No site pin yet: click the plot's spot on the map</span>}
          </div>
        )}
      </div>

      {view === "satellite" && (
        <div className="relative m-3 overflow-hidden border border-rule">
          <SatelliteMap site={draft} plan={plan} findings={findings} fixedPlan={fixedPlan} pick onChange={(s) => setDraft(s)} height="min(62vh, 620px)" fallbackCenter={AUTHORITY_CENTER[authority] ?? AUTHORITY_CENTER.LDA} />
          {!draft && (
            <div className="pointer-events-none absolute inset-x-0 top-4 z-[500] flex justify-center">
              <div className="rounded-[4px] border border-ochre/60 bg-film/90 px-4 py-2 text-sm font-semibold text-ochre backdrop-blur">
                This application has no site pin. Click the plot's location, or choose a scheme above.
              </div>
            </div>
          )}
          <div className="pointer-events-none absolute bottom-3 left-3 max-w-sm rounded-[4px] border border-rule bg-film/90 px-3 py-2 text-xs backdrop-blur">
            <div className="font-semibold">{siteCheck ? (siteCheck.status === "PASS" ? "Site inside the authority area" : siteCheck.status === "NONE" ? "Site not given" : "Check the site location") : "Site location"}</div>
            <div className="mt-0.5 text-ink-soft">{draft && !site ? "Pin placed. Rotate the drawing to match the road, then press Save alignment." : siteCheck?.detail ?? "Drag the pin or click the map, rotate the drawing to match the road, then save."}</div>
            {draft && <div className="mt-1 text-ink-faint">{draft.lat.toFixed(5)}, {draft.lng.toFixed(5)} · drawing drawn to scale</div>}
            {savedMsg && <div className="mt-1 font-semibold text-kashi">{savedMsg}</div>}
          </div>
        </div>
      )}

      {view === "drawing" && <>

      <div className="sheet-grid relative m-3 border-[1.5px] border-paper-ink/70 p-1.5 shadow-[0_24px_60px_-24px_rgba(0,0,0,.7)]">
        <div className="border border-paper-ink/40">
          <svg viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`} className="block h-[min(62vh,620px)] w-full" role="img" aria-label="Plan drawing with examiner markup" onClick={() => onSelect(null)}>
            <defs>
              <pattern id="hatch-red" width={fs * 0.6} height={fs * 0.6} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line x1="0" y1="0" x2="0" y2={fs * 0.6} stroke="#C8312B" strokeWidth={fs * 0.12} />
              </pattern>
              <pattern id="hatch-ochre" width={fs * 0.6} height={fs * 0.6} patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
                <line x1="0" y1="0" x2="0" y2={fs * 0.6} stroke="#A8681A" strokeWidth={fs * 0.12} />
              </pattern>
            </defs>

            {plan.road && plan.road.length > 1 && (
              <g>
                <polyline points={P(plan.road)} fill="none" stroke="#7D8B99" strokeWidth={1} strokeDasharray="10 4" vectorEffect="non-scaling-stroke" />
                <text x={centroid([...plan.road, plan.road[0]])[0]} y={-centroid([...plan.road, plan.road[0]])[1] + fs * 1.4} textAnchor="middle" fontSize={fs * 0.9} fill="#7D8B99" className="wide">
                  Road
                </text>
              </g>
            )}

            {/* plot boundary: long-short dash, the drafting convention for a property line */}
            <polygon points={P(plan.plot)} fill="#FFFFFF" fillOpacity={0.6} stroke="#1B2A3A" strokeWidth={1.6} strokeDasharray="14 4 3 4" vectorEffect="non-scaling-stroke" />

            {floor && <polygon points={P(floor.polygon)} fill="#DCE6F2" fillOpacity={0.75} stroke="#1F4E8C" strokeWidth={2.2} vectorEffect="non-scaling-stroke" />}

            {layers.rooms &&
              rooms.map((r) => {
                const [cx, cy] = centroid(r.polygon);
                return (
                  <g key={r.id}>
                    <polygon points={P(r.polygon)} fill="none" stroke="#5E86B8" strokeWidth={0.9} vectorEffect="non-scaling-stroke" />
                    <text x={cx} y={-cy} textAnchor="middle" fontSize={fs * 0.7} fill="#1B2A3A" className="narrow" fontWeight={600}>{r.name}</text>
                  </g>
                );
              })}

            {plan.windows.map((w, i) => (
              <polyline key={i} points={P(w)} fill="none" stroke="#1F4E8C" strokeWidth={4.5} strokeLinecap="butt" vectorEffect="non-scaling-stroke" opacity={level === 0 ? 1 : 0.25} />
            ))}

            {layers.fixed && fixedFloor && (
              <polygon points={P(fixedFloor.polygon)} fill="#2F6B4F" fillOpacity={0.08} stroke="#2F6B4F" strokeWidth={2.4} strokeDasharray="7 4" vectorEffect="non-scaling-stroke" />
            )}

            {layers.dims && level === 0 && (
              <>
                {dim(frontEdge, measurements?.front_setback, "front")}
                {dim(rearEdge, measurements?.rear_setback, "rear")}
              </>
            )}

            {layers.markup &&
              marks.map((f) => {
                const fail = f.status === "FAIL";
                const whole = ["LDA-COV-01", "LDA-FAR-01", "LDA-HT-01", "LDA-STOREY-01", "LDA-SIZE-01"].includes(f.base_rule ?? f.rule_id);
                const n = numbers[f.rule_id];
                const isSel = selected === f.rule_id;
                const largest = f.highlight.reduce((a, b) => (b.length > a.length ? b : a), f.highlight[0]);
                const c0 = centroid(largest);
                const corner = largest.reduce((a, b) => (b[0] + b[1] > a[0] + a[1] ? b : a), largest[0]);
                const [cx, cy] = whole ? [corner[0], corner[1]] : c0;
                return (
                  <g key={f.rule_id} className="cursor-pointer" onClick={(e) => { e.stopPropagation(); onSelect(f.rule_id); }}>
                    {f.highlight.map((poly, i) => (
                      <polygon key={i} points={P(poly)} fill={whole ? "none" : `url(#hatch-${fail ? "red" : "ochre"})`} fillOpacity={isSel || !selected ? 0.9 : 0.35} stroke={fail ? "#C8312B" : "#A8681A"} strokeWidth={whole ? (isSel ? 4 : 3) : isSel ? 2.6 : 1.4} strokeDasharray={whole ? "2 5" : undefined} strokeLinecap="round" vectorEffect="non-scaling-stroke" />
                    ))}
                    <g transform={`translate(${cx} ${-cy})`}>
                      <circle r={fs * (isSel ? 1.25 : 1.05)} fill={fail ? "#C8312B" : "#A8681A"} stroke="#fff" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
                      <text textAnchor="middle" dominantBaseline="central" fontSize={fs * 1.05} fill="#fff" fontWeight={700}>{n}</text>
                    </g>
                  </g>
                );
              })}
          </svg>
        </div>

        {/* title block, drawn like the title strip of a drawing sheet */}
        <div className="grid grid-cols-2 border border-t-0 border-paper-ink/40 bg-paper text-[11px] leading-tight text-paper-ink sm:grid-cols-4">
          {[["Application", `${titleBlock.id} · rev ${titleBlock.revision}`], ["Applicant", titleBlock.applicant], ["Plot", titleBlock.plot], ["Checked against", titleBlock.pack]].map(([k, v]) => (
            <div key={k} className="border-r border-paper-ink/25 px-2.5 py-1.5 last:border-r-0">
              <div className="text-[#5A6B7D]">{k}</div>
              <div className="mt-0.5 font-semibold">{v}</div>
            </div>
          ))}
        </div>

        {decision && (
          <div className="pointer-events-none absolute left-6 top-6">
            <div className={`stamp-in flex h-36 w-36 flex-col items-center justify-center rounded-full border-[3px] text-center ${decision.decision === "approve" ? "border-[#13897F] text-[#13897F]" : "border-[#C8312B] text-[#C8312B]"}`} style={{ background: "rgba(251,252,250,.82)" }}>
              <div className="rounded-full border px-3 py-0.5 text-[10px] font-semibold wide" style={{ borderColor: "currentColor" }}>{titleBlock.pack.split(" ")[0]}</div>
              <div className="mt-1 text-xl font-black leading-none wide">{decision.decision === "approve" ? "APPROVED" : "RETURNED"}</div>
              <div className="mt-1 max-w-[110px] truncate text-[10px] font-semibold">{decision.officer}</div>
              <div className="text-[10px]">{new Date(decision.at).toLocaleDateString()}</div>
            </div>
          </div>
        )}
      </div>

      </>}

      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 px-4 pb-3 text-xs text-ink-soft">
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-5 border border-[#5E86B8] bg-[#DCE6F2]" />Built footprint</span>
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-5" style={{ background: "repeating-linear-gradient(45deg,#F2545B 0 2px,transparent 2px 5px)" }} />Fails a rule</span>
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-5" style={{ background: "repeating-linear-gradient(-45deg,#F5A524 0 2px,transparent 2px 5px)" }} />Officer to check</span>
        {fixedPlan && <span className="flex items-center gap-1.5"><span className="h-2.5 w-5 border-2 border-dashed border-stamp" />Footprint after suggested fix</span>}
        <span className="ml-auto">Units: feet and inches</span>
      </div>
    </div>
  );
}
