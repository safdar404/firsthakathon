import { useEffect, useRef } from "react";
import { geoDistance, geoGraticule10, geoInterpolate, geoOrthographic, geoPath } from "d3-geo";
import { feature } from "topojson-client";
import world from "world-atlas/countries-110m.json";

export type GlobePoint = { id: string; lat: number; lng: number; verdict: string | null; created_at: string };

const CITIES: [string, number, number][] = [
  ["Lahore", 31.5204, 74.3587], ["Islamabad", 33.6844, 73.0479], ["Karachi", 24.8607, 67.0011], ["Faisalabad", 31.4504, 73.135],
  ["Multan", 30.1575, 71.5249], ["Peshawar", 34.0151, 71.5249], ["Quetta", 30.1798, 66.975], ["Rawalpindi", 33.5651, 73.0169],
];
const HQ: [number, number] = [74.3587, 31.5204];
const PAK_CENTER: [number, number] = [-70.5, -30.2];
const COLOR: Record<string, string> = { COMPLIANT: "#2EC4B6", NON_COMPLIANT: "#F2545B", NEEDS_OFFICER_REVIEW: "#F5A524" };

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const countries = (feature(world as any, (world as any).objects.countries) as any).features as any[];
const pakistan = countries.find((c) => String(c.id) === "586");

export default function Globe({ points }: { points: GlobePoint[] }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const pts = useRef(points);
  pts.current = points;

  useEffect(() => {
    const cv = canvas.current!;
    const ctx = cv.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let size = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const proj = geoOrthographic().clipAngle(90).precision(0.4);
    const path = geoPath(proj, ctx);
    const grat = geoGraticule10();
    let rot: [number, number] = reduce ? PAK_CENTER : [-10, -12];
    let drag: { x: number; y: number; r: [number, number] } | null = null;
    let lastInteract = -1e9;
    const t0 = performance.now();
    let raf = 0;
    let visible = true;

    const resize = () => {
      const w = cv.parentElement!.clientWidth;
      size = Math.min(w, 600);
      cv.width = size * dpr;
      cv.height = size * dpr;
      cv.style.width = `${size}px`;
      cv.style.height = `${size}px`;
      proj.translate([size / 2, size / 2]).scale(size / 2 - 14);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(cv.parentElement!);

    const frame = (now: number) => {
      const t = (now - t0) / 1000;
      if (!drag && !reduce && now - lastInteract > 2500) {
        // spin in from the west, ease onto Pakistan, then sway gently
        const settle = Math.min(1, t / 4.5);
        const e = 1 - Math.pow(1 - settle, 3);
        const target: [number, number] = [PAK_CENTER[0] + Math.sin(t * 0.25) * 9 * e, PAK_CENTER[1] + Math.sin(t * 0.17) * 3 * e];
        rot = [rot[0] + (target[0] - rot[0]) * (0.02 + 0.05 * e), rot[1] + (target[1] - rot[1]) * (0.02 + 0.05 * e)];
      }
      proj.rotate(rot);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size, size);
      const r = proj.scale();
      const c = size / 2;

      // atmosphere
      const glow = ctx.createRadialGradient(c, c, r * 0.9, c, c, r * 1.12);
      glow.addColorStop(0, "rgba(46,196,182,0.28)");
      glow.addColorStop(1, "rgba(46,196,182,0)");
      ctx.fillStyle = glow;
      ctx.beginPath(); ctx.arc(c, c, r * 1.12, 0, Math.PI * 2); ctx.fill();

      // ocean
      const ocean = ctx.createRadialGradient(c - r * 0.35, c - r * 0.4, r * 0.1, c, c, r);
      ocean.addColorStop(0, "#1A3478");
      ocean.addColorStop(1, "#0A1636");
      ctx.fillStyle = ocean;
      ctx.beginPath(); path({ type: "Sphere" }); ctx.fill();

      ctx.beginPath(); path(grat); ctx.strokeStyle = "rgba(125,151,255,0.10)"; ctx.lineWidth = 0.6; ctx.stroke();

      ctx.beginPath(); countries.forEach((f) => path(f)); ctx.fillStyle = "#1F3779"; ctx.fill();
      ctx.strokeStyle = "rgba(157,176,255,0.28)"; ctx.lineWidth = 0.5; ctx.stroke();

      if (pakistan) {
        ctx.beginPath(); path(pakistan);
        ctx.fillStyle = "rgba(46,196,182,0.30)"; ctx.fill();
        ctx.strokeStyle = "#2EC4B6"; ctx.lineWidth = 1.4; ctx.stroke();
      }

      const center: [number, number] = [-rot[0], -rot[1]];
      const vis = (lng: number, lat: number) => geoDistance([lng, lat], center) < Math.PI / 2 - 0.05;

      // data flows: each application to the processing hub
      const list = pts.current.slice(0, 80);
      list.forEach((p, i) => {
        if (!vis(p.lng, p.lat)) return;
        const interp = geoInterpolate([p.lng, p.lat], HQ);
        const phase = (t * 0.35 + i * 0.137) % 1;
        ctx.beginPath();
        for (let k = 0; k <= 24; k++) {
          const q = proj(interp(k / 24));
          if (!q) continue;
          k === 0 ? ctx.moveTo(q[0], q[1]) : ctx.lineTo(q[0], q[1]);
        }
        ctx.strokeStyle = "rgba(125,151,255,0.25)"; ctx.lineWidth = 0.8; ctx.stroke();
        const m = proj(interp(phase));
        if (m) { ctx.fillStyle = "rgba(234,240,255,0.85)"; ctx.beginPath(); ctx.arc(m[0], m[1], 1.3, 0, Math.PI * 2); ctx.fill(); }
      });

      // city labels
      ctx.font = "500 11px 'Archivo Variable', sans-serif";
      const placed: [number, number][] = [];
      CITIES.forEach(([name, lat, lng]) => {
        if (!vis(lng, lat)) return;
        const q = proj([lng, lat]);
        if (!q) return;
        ctx.fillStyle = "rgba(234,240,255,0.55)"; ctx.beginPath(); ctx.arc(q[0], q[1], 1.6, 0, Math.PI * 2); ctx.fill();
        if (placed.some(([x, y]) => Math.abs(x - q[0]) < 70 && Math.abs(y - q[1]) < 16)) return; // avoid overlapping labels
        placed.push([q[0], q[1]]);
        ctx.fillStyle = "rgba(200,212,240,0.9)";
        ctx.fillText(name, q[0] + 6, q[1] - 5);
      });

      // activity pulses, coloured by pre-scrutiny result
      list.forEach((p, i) => {
        if (!vis(p.lng, p.lat)) return;
        const q = proj([p.lng, p.lat]);
        if (!q) return;
        const col = COLOR[p.verdict ?? ""] ?? "#EAF0FF";
        const ph = (t * 0.6 + i * 0.23) % 1;
        ctx.strokeStyle = col; ctx.globalAlpha = (1 - ph) * 0.9; ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.arc(q[0], q[1], 3 + ph * 16, 0, Math.PI * 2); ctx.stroke();
        ctx.globalAlpha = 1; ctx.fillStyle = col;
        ctx.beginPath(); ctx.arc(q[0], q[1], 3.2, 0, Math.PI * 2); ctx.fill();
      });

      if (visible && !reduce) raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    if (reduce) { const id = setInterval(() => frame(performance.now()), 1000); return () => { clearInterval(id); ro.disconnect(); }; }

    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      if (visible) { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); }
    });
    io.observe(cv);

    const down = (e: PointerEvent) => { drag = { x: e.clientX, y: e.clientY, r: rot }; cv.setPointerCapture(e.pointerId); };
    const move = (e: PointerEvent) => {
      if (!drag) return;
      const k = 0.35;
      rot = [drag.r[0] + (e.clientX - drag.x) * k, Math.max(-60, Math.min(60, drag.r[1] - (e.clientY - drag.y) * k))];
      lastInteract = performance.now();
    };
    const up = () => { drag = null; lastInteract = performance.now(); };
    cv.addEventListener("pointerdown", down);
    cv.addEventListener("pointermove", move);
    cv.addEventListener("pointerup", up);
    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); io.disconnect();
      cv.removeEventListener("pointerdown", down); cv.removeEventListener("pointermove", move); cv.removeEventListener("pointerup", up);
    };
  }, []);

  return <canvas ref={canvas} className="mx-auto block cursor-grab touch-none active:cursor-grabbing" role="img" aria-label="Globe centred on Pakistan showing where plans are being checked" />;
}
