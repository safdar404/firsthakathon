import { useEffect, useRef, useState } from "react";
import { Crosshair, Minus, Pause, Play, Plus, X } from "lucide-react";
import { geoContains, geoDistance, geoGraticule10, geoInterpolate, geoOrthographic, geoPath } from "d3-geo";
import { feature } from "topojson-client";
import world from "world-atlas/countries-110m.json";

export type GlobePoint = { id: string; lat: number; lng: number; verdict: string | null; created_at: string; scheme?: string; authority?: string; status?: string };

const CITIES: [string, number, number][] = [
  ["Lahore", 31.5204, 74.3587], ["Islamabad", 33.6844, 73.0479], ["Karachi", 24.8607, 67.0011], ["Faisalabad", 31.4504, 73.135],
  ["Multan", 30.1575, 71.5249], ["Peshawar", 34.0151, 71.5249], ["Quetta", 30.1798, 66.975], ["Rawalpindi", 33.5651, 73.0169],
];
const HQ: [number, number] = [74.3587, 31.5204];
const PAK: [number, number] = [-70.5, -30.2]; // rotation that centres Pakistan
const COLOR: Record<string, string> = { COMPLIANT: "#2FD08A", NON_COMPLIANT: "#F2545B", NEEDS_OFFICER_REVIEW: "#F5A524" };
const LABEL: Record<string, string> = { COMPLIANT: "Compliant", NON_COMPLIANT: "Non-compliant", NEEDS_OFFICER_REVIEW: "Needs officer review" };
const K_MIN = 0.8, K_MAX = 8;

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const countries = (feature(world as any, (world as any).objects.countries) as any).features as any[];
const pakistan = countries.find((c) => String(c.id) === "586");
const wrap = (a: number) => ((((a + 180) % 360) + 360) % 360) - 180;

type Api = { zoomBy: (f: number) => void; focusPakistan: () => void; setPlaying: (p: boolean) => void };
type Pick = { kind: "point"; p: GlobePoint; x: number; y: number } | { kind: "place"; name: string; x: number; y: number };

export default function Globe({ points, onOpen }: { points: GlobePoint[]; onOpen?: (id: string) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const pts = useRef(points);
  pts.current = points;
  const api = useRef<Api | null>(null);
  const [playing, setPlaying] = useState(true);
  const [pick, setPick] = useState<Pick | null>(null);
  const [zoomPct, setZoomPct] = useState(100);

  useEffect(() => {
    const cv = canvas.current!;
    const ctx = cv.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const proj = geoOrthographic().clipAngle(90).precision(0.4);
    const path = geoPath(proj, ctx);
    const grat = geoGraticule10();
    let size = 0;
    let base = 0; // radius at zoom 1
    let k = 1; // zoom
    let rot: [number, number] = reduce ? [...PAK] : [10, -22];
    let auto = !reduce;
    let pausedUntil = 0;
    let dwellUntil = 0;
    let fly: { from: [number, number]; to: [number, number]; kFrom: number; kTo: number; t0: number } | null = null;
    let drag: { x: number; y: number; r: [number, number]; moved: boolean } | null = null;
    let last = performance.now();
    let raf = 0;
    let visible = true;

    const resize = () => {
      const w = cv.parentElement!.clientWidth;
      size = Math.max(220, Math.min(w, 420));
      cv.width = size * dpr;
      cv.height = size * dpr;
      cv.style.width = `${size}px`;
      cv.style.height = `${size}px`;
      base = size / 2 - 22;
      proj.translate([size / 2, size / 2]);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(cv.parentElement!);

    const setK = (v: number) => { k = Math.max(K_MIN, Math.min(K_MAX, v)); setZoomPct(Math.round(k * 100)); };
    const pause = () => { pausedUntil = performance.now() + 7000; };
    const flyTo = (to: [number, number], kTo = k) => { fly = { from: [...rot], to, kFrom: k, kTo, t0: performance.now() }; pause(); };

    api.current = {
      zoomBy: (f) => { setK(k * f); pause(); },
      focusPakistan: () => { setPick(null); flyTo([...PAK], 3.4); },
      setPlaying: (p) => { auto = p && !reduce; pausedUntil = 0; },
    };

    const frame = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const t = now / 1000;
      if (fly) {
        const u = Math.min(1, (now - fly.t0) / 1100);
        const e = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
        rot = [fly.from[0] + wrap(fly.to[0] - fly.from[0]) * e, fly.from[1] + (fly.to[1] - fly.from[1]) * e];
        setK(fly.kFrom + (fly.kTo - fly.kFrom) * e);
        if (u >= 1) fly = null;
      } else if (auto && !drag && now > pausedUntil) {
        // world tour: spin east; slow down over Pakistan and linger there each turn
        const d = Math.abs(wrap(rot[0] - PAK[0]));
        if (d < 1.2 && now > dwellUntil + 6000) dwellUntil = now + 4500;
        const speed = now < dwellUntil ? 0 : 14 * Math.max(0.12, Math.min(1, d / 45));
        rot = [wrap(rot[0] - speed * dt), rot[1] + (PAK[1] - rot[1]) * Math.min(1, dt * 1.5)];
        if (k > 1.001) setK(k + (1 - k) * Math.min(1, dt * 1.2));
      }
      proj.rotate(rot).scale(base * k);

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size, size);
      const r = proj.scale();
      const c = size / 2;
      ctx.save();
      ctx.beginPath(); ctx.rect(0, 0, size, size); ctx.clip();

      const glow = ctx.createRadialGradient(c, c, r * 0.92, c, c, r * 1.1);
      glow.addColorStop(0, "rgba(47,208,138,0.30)");
      glow.addColorStop(1, "rgba(47,208,138,0)");
      ctx.fillStyle = glow;
      ctx.beginPath(); ctx.arc(c, c, r * 1.1, 0, Math.PI * 2); ctx.fill();

      const ocean = ctx.createRadialGradient(c - r * 0.35, c - r * 0.4, r * 0.1, c, c, r);
      ocean.addColorStop(0, "#124636");
      ocean.addColorStop(1, "#04130D");
      ctx.fillStyle = ocean;
      ctx.beginPath(); path({ type: "Sphere" }); ctx.fill();

      ctx.beginPath(); path(grat); ctx.strokeStyle = "rgba(142,197,255,0.09)"; ctx.lineWidth = 0.6; ctx.stroke();
      ctx.beginPath(); countries.forEach((f) => path(f)); ctx.fillStyle = "#1C4A35"; ctx.fill();
      ctx.strokeStyle = "rgba(170,225,195,0.30)"; ctx.lineWidth = 0.5; ctx.stroke();
      if (pakistan) {
        ctx.beginPath(); path(pakistan);
        ctx.fillStyle = "rgba(47,208,138,0.38)"; ctx.fill();
        ctx.strokeStyle = "#2FD08A"; ctx.lineWidth = 1.5; ctx.stroke();
      }

      const center: [number, number] = [-rot[0], -rot[1]];
      const vis = (lng: number, lat: number) => geoDistance([lng, lat], center) < Math.PI / 2 - 0.03;
      const list = pts.current.slice(0, 120);

      list.forEach((p, i) => {
        if (!vis(p.lng, p.lat)) return;
        const interp = geoInterpolate([p.lng, p.lat], HQ);
        ctx.beginPath();
        for (let s = 0; s <= 20; s++) {
          const q = proj(interp(s / 20));
          if (q) s === 0 ? ctx.moveTo(q[0], q[1]) : ctx.lineTo(q[0], q[1]);
        }
        ctx.strokeStyle = "rgba(142,197,255,0.25)"; ctx.lineWidth = 0.8; ctx.stroke();
        const m = proj(interp((t * 0.35 + i * 0.137) % 1));
        if (m) { ctx.fillStyle = "rgba(232,245,238,0.9)"; ctx.beginPath(); ctx.arc(m[0], m[1], 1.3, 0, Math.PI * 2); ctx.fill(); }
      });

      ctx.font = "500 11px 'Archivo Variable', sans-serif";
      const placed: [number, number][] = [];
      CITIES.forEach(([name, lat, lng]) => {
        if (!vis(lng, lat)) return;
        const q = proj([lng, lat]);
        if (!q) return;
        ctx.fillStyle = "rgba(232,245,238,0.6)"; ctx.beginPath(); ctx.arc(q[0], q[1], 1.6, 0, Math.PI * 2); ctx.fill();
        if (placed.some(([x, y]) => Math.abs(x - q[0]) < 66 && Math.abs(y - q[1]) < 15)) return;
        placed.push([q[0], q[1]]);
        ctx.fillStyle = "rgba(205,232,216,0.92)";
        ctx.fillText(name, q[0] + 6, q[1] - 5);
      });

      list.forEach((p, i) => {
        if (!vis(p.lng, p.lat)) return;
        const q = proj([p.lng, p.lat]);
        if (!q) return;
        const col = COLOR[p.verdict ?? ""] ?? "#E8F5EE";
        const ph = (t * 0.6 + i * 0.23) % 1;
        ctx.strokeStyle = col; ctx.globalAlpha = (1 - ph) * 0.9; ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.arc(q[0], q[1], 3 + ph * 14, 0, Math.PI * 2); ctx.stroke();
        ctx.globalAlpha = 1; ctx.fillStyle = col;
        ctx.beginPath(); ctx.arc(q[0], q[1], 3.4, 0, Math.PI * 2); ctx.fill();
      });
      ctx.restore();

      if (visible) raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);

    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      if (visible) { cancelAnimationFrame(raf); last = performance.now(); raf = requestAnimationFrame(frame); }
    });
    io.observe(cv);

    const local = (e: { clientX: number; clientY: number }) => {
      const b = cv.getBoundingClientRect();
      return [e.clientX - b.left, e.clientY - b.top] as [number, number];
    };
    const down = (e: PointerEvent) => { drag = { x: e.clientX, y: e.clientY, r: [...rot], moved: false }; fly = null; cv.setPointerCapture(e.pointerId); };
    const move = (e: PointerEvent) => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      const s = 0.32 / k;
      rot = [wrap(drag.r[0] + dx * s), Math.max(-75, Math.min(75, drag.r[1] - dy * s))];
      pause();
    };
    const up = (e: PointerEvent) => {
      const d = drag;
      drag = null;
      pause();
      if (!d || d.moved) return;
      // click: an activity point first, otherwise the country under the cursor
      const [x, y] = local(e);
      const center: [number, number] = [-rot[0], -rot[1]];
      let best: GlobePoint | null = null;
      let bd = 12;
      for (const p of pts.current) {
        if (geoDistance([p.lng, p.lat], center) > Math.PI / 2) continue;
        const q = proj([p.lng, p.lat]);
        if (!q) continue;
        const dd = Math.hypot(q[0] - x, q[1] - y);
        if (dd < bd) { bd = dd; best = p; }
      }
      if (best) { setPick({ kind: "point", p: best, x, y }); return; }
      const ll = proj.invert?.([x, y]);
      if (!ll || geoDistance(ll as [number, number], center) > Math.PI / 2) { setPick(null); return; }
      const country = countries.find((f) => geoContains(f, ll as [number, number]));
      setPick({ kind: "place", name: country?.properties?.name ?? "Ocean", x, y });
      flyTo([-ll[0], -ll[1]], Math.max(k, country && String(country.id) === "586" ? 3.4 : 1.8));
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      setK(k * Math.exp(-e.deltaY * 0.0015));
      fly = null;
      pause();
    };
    cv.addEventListener("pointerdown", down);
    cv.addEventListener("pointermove", move);
    cv.addEventListener("pointerup", up);
    cv.addEventListener("wheel", wheel, { passive: false });
    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); io.disconnect();
      cv.removeEventListener("pointerdown", down); cv.removeEventListener("pointermove", move);
      cv.removeEventListener("pointerup", up); cv.removeEventListener("wheel", wheel);
    };
  }, []);

  const toggle = () => { const p = !playing; setPlaying(p); api.current?.setPlaying(p); };

  return (
    <div className="relative mx-auto aspect-square w-full max-w-[420px]">
      <canvas ref={canvas} className="block cursor-grab touch-none rounded-2xl active:cursor-grabbing" role="img"
        aria-label="Globe touring the world and focusing on Pakistan, showing where plans are being checked. Drag to turn, scroll to zoom, click a point to open it." />

      <div className="absolute right-1 top-1/2 flex -translate-y-1/2 flex-col overflow-hidden rounded-[6px] border border-rule bg-film/80 backdrop-blur">
        <button aria-label="Zoom in" title="Zoom in" onClick={() => api.current?.zoomBy(1.4)} className="p-2 text-ink-soft hover:bg-raised hover:text-ink"><Plus size={15} /></button>
        <button aria-label="Zoom out" title="Zoom out" onClick={() => api.current?.zoomBy(1 / 1.4)} className="border-t border-rule p-2 text-ink-soft hover:bg-raised hover:text-ink"><Minus size={15} /></button>
        <button aria-label="Focus on Pakistan" title="Focus on Pakistan" onClick={() => api.current?.focusPakistan()} className="border-t border-rule p-2 text-kashi hover:bg-raised"><Crosshair size={15} /></button>
        <button aria-label={playing ? "Pause the world tour" : "Resume the world tour"} title={playing ? "Pause" : "Resume tour"} onClick={toggle} className="border-t border-rule p-2 text-ink-soft hover:bg-raised hover:text-ink">
          {playing ? <Pause size={15} /> : <Play size={15} />}
        </button>
      </div>
      <span className="absolute bottom-1 right-1 rounded-[3px] bg-film/70 px-1.5 py-0.5 text-[10px] text-ink-faint">{zoomPct}%</span>

      {pick && (
        <div className="absolute z-10 w-56 rounded-[6px] border border-rule bg-film/95 p-3 text-xs shadow-xl backdrop-blur"
          style={{ left: Math.min(Math.max(pick.x - 112, 0), (canvas.current?.clientWidth ?? 420) - 224), top: Math.min(pick.y + 14, (canvas.current?.clientHeight ?? 420) - 120) }}>
          <button aria-label="Close" onClick={() => setPick(null)} className="absolute right-1.5 top-1.5 text-ink-faint hover:text-ink"><X size={13} /></button>
          {pick.kind === "point" ? (
            <>
              <div className="flex items-center gap-1.5 font-semibold"><span className="h-2 w-2 rounded-full" style={{ background: COLOR[pick.p.verdict ?? ""] ?? "#E8F5EE" }} />{pick.p.id}</div>
              <div className="mt-1 text-ink-soft">{[pick.p.scheme, pick.p.authority].filter(Boolean).join(" · ") || "Site"}</div>
              <div className="mt-0.5 text-ink-soft">{pick.p.verdict ? LABEL[pick.p.verdict] : "Checking"}{pick.p.status ? ` · ${pick.p.status.replace("_", " ")}` : ""}</div>
              {onOpen && <button className="btn-ink mt-2 w-full justify-center py-1 text-xs" onClick={() => onOpen(pick.p.id)}>Open application</button>}
            </>
          ) : (
            <>
              <div className="font-semibold">{pick.name}</div>
              <div className="mt-1 text-ink-soft">{pick.name === "Pakistan" ? "Zoomed in. Click a pulsing point to open an application." : "Drag to explore, or use the target button to return to Pakistan."}</div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
