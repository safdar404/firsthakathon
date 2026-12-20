import { Fragment, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Download, FileUp, Loader2, MapPin, Play } from "lucide-react";
import SatelliteMap, { type Site } from "../components/SatelliteMap";
import { api, type Sample } from "../lib/api";
import { VerdictBadge } from "../lib/ui";
import { PageHeader } from "./Desk";

const AUTHORITIES = [
  { id: "LDA", label: "LDA · Lahore Development Authority", ready: true },
  { id: "CDA", label: "CDA · Islamabad (LDA demo rules, officer review)", ready: true },
  { id: "FDA", label: "FDA · Faisalabad (LDA demo rules, officer review)", ready: true },
  { id: "RDA", label: "RDA · Rawalpindi (LDA demo rules, officer review)", ready: true },
  { id: "MDA", label: "MDA · Multan (LDA demo rules, officer review)", ready: true },
];

const SCHEMES: { name: string; authority: string; lat: number; lng: number }[] = [
  { name: "Johar Town", authority: "LDA", lat: 31.4697, lng: 74.2728 },
  { name: "DHA Phase 6", authority: "LDA", lat: 31.472, lng: 74.457 },
  { name: "Bahria Town Lahore", authority: "LDA", lat: 31.37, lng: 74.185 },
  { name: "Gulberg III", authority: "LDA", lat: 31.512, lng: 74.345 },
  { name: "Model Town", authority: "LDA", lat: 31.483, lng: 74.326 },
  { name: "Wapda Town", authority: "LDA", lat: 31.43, lng: 74.265 },
  { name: "F-11, Islamabad", authority: "CDA", lat: 33.683, lng: 72.988 },
  { name: "Madina Town, Faisalabad", authority: "FDA", lat: 31.43, lng: 73.11 },
  { name: "Satellite Town, Rawalpindi", authority: "RDA", lat: 33.638, lng: 73.07 },
  { name: "Gulgasht, Multan", authority: "MDA", lat: 30.22, lng: 71.48 },
];

const LAYERS: [string, string][] = [
  ["PLOT", "closed polyline: plot boundary"],
  ["ROAD", "line along the road side"],
  ["FLOOR_0, FLOOR_1 …", "closed polyline per floor footprint"],
  ["ROOM_0, ROOM_1 …", "closed polyline per room, with its name as text inside"],
  ["WINDOW", "lines on walls where windows are"],
  ["META", "text such as STOREYS=2 and HEIGHT=30"],
];

export default function NewCheck() {
  const nav = useNavigate();
  const [samples, setSamples] = useState<Sample[]>([]);
  const [sample, setSample] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [form, setForm] = useState({ applicant: "", authority: "LDA", scheme: "", plot_no: "", declared_marla: "" });
  const [site, setSite] = useState<Site | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { api.samples().then(setSamples).catch(() => setSamples([])); }, []);

  const pickSample = (s: Sample) => {
    setSample(s.id);
    setFile(null);
    setForm((f) => ({ ...f, declared_marla: String(s.declared_marla), scheme: f.scheme || "Johar Town", plot_no: f.plot_no || "Demo", applicant: f.applicant || "Muhammad Safdar" }));
    if (!site) setSite({ lat: 31.4697, lng: 74.2728, rotation: 0 });
  };
  const pickFile = (f: File | undefined) => {
    if (!f) return;
    setFile(f);
    setSample(null);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!sample && !file) { setErr("Choose a drawing to check: upload a file or pick a sample plan."); return; }
    setBusy(true);
    try {
      const fd = new FormData();
      Object.entries(form).forEach(([k, v]) => v && fd.append(k, v));
      if (site) { fd.append("lat", String(site.lat)); fd.append("lng", String(site.lng)); fd.append("rotation", String(site.rotation)); }
      if (sample) fd.append("sample_id", sample);
      if (file) fd.append("file", file);
      const r = await api.create(fd);
      nav(`/submissions/${r.id}`, { state: { fresh: true } });
    } catch (e2) {
      setErr((e2 as Error).message);
      setBusy(false);
    }
  };

  const marla = parseFloat(form.declared_marla);
  return (
    <div>
      <PageHeader title="Check a plan" lead="Upload the drawing and the plot details. The agents read and measure it; the coded rules decide; an officer signs off." />
      <form onSubmit={submit} className="grid gap-8 px-6 py-6 lg:grid-cols-[1fr_380px] lg:px-10">
        <section>
          <h2 className="text-base font-bold">Drawing</h2>
          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); pickFile(e.dataTransfer.files[0]); }}
            className={`desk-grid mt-3 flex flex-col items-center justify-center border-[1.5px] border-dashed px-6 py-10 text-center ${drag ? "border-kashi" : "border-rule"}`}
          >
            <FileUp size={28} className="text-kashi" />
            {file ? (
              <p className="mt-3 text-sm"><span className="font-semibold">{file.name}</span> · {(file.size / 1024).toFixed(0)} KB</p>
            ) : (
              <p className="mt-3 text-sm text-ink-soft">Drop a <span className="font-semibold text-ink">DXF</span> here, or a PDF or image scan</p>
            )}
            <button type="button" className="btn-line mt-4" onClick={() => input.current?.click()}>Choose file</button>
            <input ref={input} type="file" accept=".dxf,.pdf,.png,.jpg,.jpeg,.json" className="sr-only" onChange={(e) => pickFile(e.target.files?.[0])} />
            <p className="mt-3 max-w-md text-xs text-ink-faint">DXF files are measured automatically. Scans and PDFs go to an officer with the file attached, because measuring them is not yet reliable enough.</p>
          </div>

          <h2 className="mt-8 text-base font-bold">Or use a sample LDA plan</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {samples.map((s) => (
              <button type="button" key={s.id} onClick={() => pickSample(s)} aria-pressed={sample === s.id}
                className={`border bg-sheet p-4 text-left transition-colors ${sample === s.id ? "border-kashi ring-1 ring-kashi" : "border-rule hover:border-kashi/60"}`}>
                <div className="flex items-start justify-between gap-2">
                  <span className="text-sm font-semibold">{s.title}</span>
                  <a href={`${api.base}/api/samples/${s.id}.dxf`} onClick={(e) => e.stopPropagation()} className="text-ink-faint hover:text-cyan" aria-label={`Download ${s.title} DXF`}><Download size={15} /></a>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-ink-soft">{s.description}</p>
                <div className="mt-3 flex items-center gap-2 text-[11px] text-ink-faint">Expected result <VerdictBadge v={s.expected} /></div>
              </button>
            ))}
          </div>

          <h2 className="mt-8 flex items-center gap-2 text-base font-bold"><MapPin size={17} className="text-kashi" />Site location</h2>
          <p className="mt-1 text-xs text-ink-soft">Pin the plot on satellite imagery. The Location Agent checks it lies inside the authority's area, and the officer compares the drawing with the site.</p>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <div className="min-w-[220px] flex-1">
              <label className="label" htmlFor="scheme-pick">Jump to a scheme</label>
              <select id="scheme-pick" className="field" defaultValue="" onChange={(e) => {
                const sc = SCHEMES.find((x) => x.name === e.target.value);
                if (sc) { setSite({ lat: sc.lat, lng: sc.lng, rotation: site?.rotation ?? 0 }); setForm((f) => ({ ...f, scheme: sc.name, authority: sc.authority })); }
              }}>
                <option value="" disabled>Choose a scheme or society</option>
                {SCHEMES.map((x) => <option key={x.name} value={x.name}>{x.name} ({x.authority})</option>)}
              </select>
            </div>
            <div className="text-xs text-ink-soft">{site ? <>Pin at <span className="font-semibold text-ink">{site.lat.toFixed(5)}, {site.lng.toFixed(5)}</span> <button type="button" className="ml-2 text-red hover:underline" onClick={() => setSite(null)}>Clear</button></> : "No pin yet: click the map"}</div>
          </div>
          <div className="mt-3 overflow-hidden border border-rule">
            <SatelliteMap site={site} pick onChange={setSite} height={340} />
          </div>

          <details className="mt-8 border-t border-rule pt-4 text-sm">
            <summary className="cursor-pointer font-semibold">How to prepare a DXF</summary>
            <p className="mt-2 text-xs text-ink-soft">Draw in feet (or set drawing units) and put each element on these layers:</p>
            <dl className="mt-2 grid gap-x-6 gap-y-1 text-xs sm:grid-cols-[180px_1fr]">
              {LAYERS.map(([k, v]) => (<Fragment key={k}><dt className="font-semibold">{k}</dt><dd className="text-ink-soft">{v}</dd></Fragment>))}
            </dl>
          </details>
        </section>

        <aside className="lg:sticky lg:top-6 lg:self-start">
          <div className="panel p-5">
            <h2 className="text-base font-bold">Application details</h2>
            <div className="mt-4 space-y-3.5">
              <div><label className="label" htmlFor="ap">Applicant or architect</label><input id="ap" className="field" value={form.applicant} onChange={(e) => setForm({ ...form, applicant: e.target.value })} placeholder="Name" /></div>
              <div>
                <label className="label" htmlFor="au">Authority</label>
                <select id="au" className="field" value={form.authority} onChange={(e) => setForm({ ...form, authority: e.target.value })}>
                  {AUTHORITIES.map((a) => <option key={a.id} value={a.id} disabled={!a.ready}>{a.label}</option>)}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div><label className="label" htmlFor="sc">Scheme or society</label><input id="sc" className="field" value={form.scheme} onChange={(e) => setForm({ ...form, scheme: e.target.value })} placeholder="e.g. Johar Town" /></div>
                <div><label className="label" htmlFor="pn">Plot no.</label><input id="pn" className="field" value={form.plot_no} onChange={(e) => setForm({ ...form, plot_no: e.target.value })} placeholder="e.g. 123-B" /></div>
              </div>
              <div>
                <label className="label" htmlFor="dm">Declared plot size (marla)</label>
                <input id="dm" type="number" step="0.01" min="1" className="field" value={form.declared_marla} onChange={(e) => setForm({ ...form, declared_marla: e.target.value })} placeholder="e.g. 10" />
                <p className="mt-1 text-[11px] text-ink-faint">{marla > 0 ? `${(marla * 225).toLocaleString()} sq ft at 225 sq ft per marla${marla >= 20 ? ` · ${(marla / 20).toFixed(2)} kanal` : ""}. Compared with the drawn plot.` : "Compared with the drawn plot to catch size-band errors."}</p>
              </div>
            </div>
            {err && <p className="mt-4 border-l-2 border-red bg-red-soft/60 px-3 py-2 text-xs text-red">{err}</p>}
            <button className="btn-ink mt-5 w-full justify-center py-2.5" disabled={busy}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : <Play size={16} />}Run pre-scrutiny
            </button>
          </div>
        </aside>
      </form>
    </div>
  );
}
