import { useEffect, useRef } from "react";
import L from "leaflet";
import type { Finding, Plan, Pt } from "../lib/api";

export type Site = { lat: number; lng: number; rotation: number };

type Props = {
  site: Site | null;
  plan?: Plan | null;
  findings?: Finding[];
  fixedPlan?: Plan | null;
  pick?: boolean; // click / drag to place the pin
  onChange?: (s: Site) => void;
  height?: number | string;
  showFixed?: boolean;
  fallbackCenter?: [number, number]; // where to open when there is no pin yet
};

const IMAGERY = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const LABELS = "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}";
const PAKISTAN: L.LatLngExpression = [30.6, 70.5];

const pinIcon = L.divIcon({
  className: "",
  html: `<div style="width:22px;height:22px;border-radius:50% 50% 50% 0;background:#2FD08A;transform:rotate(-45deg);border:2px solid #06160F;box-shadow:0 0 0 4px rgba(47,208,138,.35)"></div>`,
  iconSize: [22, 22],
  iconAnchor: [11, 22],
});

/** Plan coordinates (feet, local) -> lat/lng, with the plot centroid on the pin. */
export function projector(plan: Plan, site: Site) {
  const xs = plan.plot.map((p) => p[0]);
  const ys = plan.plot.map((p) => p[1]);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const th = (-site.rotation * Math.PI) / 180;
  const mPerDegLat = 111320;
  const mPerDegLng = 111320 * Math.cos((site.lat * Math.PI) / 180);
  return (p: Pt): L.LatLngTuple => {
    const x = (p[0] - cx) * 0.3048;
    const y = (p[1] - cy) * 0.3048;
    const e = x * Math.cos(th) - y * Math.sin(th);
    const n = x * Math.sin(th) + y * Math.cos(th);
    return [site.lat + n / mPerDegLat, site.lng + e / mPerDegLng];
  };
}

export default function SatelliteMap({ site, plan, findings = [], fixedPlan, pick, onChange, height = 520, showFixed = true, fallbackCenter }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const overlay = useRef<L.LayerGroup | null>(null);
  const marker = useRef<L.Marker | null>(null);
  const fitted = useRef<string>("");
  const cb = useRef(onChange);
  cb.current = onChange;
  const siteRef = useRef(site);
  siteRef.current = site;

  useEffect(() => {
    const m = L.map(el.current!, { zoomControl: true, attributionControl: true, maxZoom: 21 }).setView(site ? [site.lat, site.lng] : fallbackCenter ?? PAKISTAN, site ? 18 : fallbackCenter ? 12 : 5);
    L.tileLayer(IMAGERY, { maxNativeZoom: 19, maxZoom: 21, attribution: "Imagery © Esri, Maxar, Earthstar Geographics" }).addTo(m);
    L.tileLayer(LABELS, { maxNativeZoom: 19, maxZoom: 21, opacity: 0.85 }).addTo(m);
    overlay.current = L.layerGroup().addTo(m);
    if (pick) {
      m.on("click", (e: L.LeafletMouseEvent) => cb.current?.({ lat: e.latlng.lat, lng: e.latlng.lng, rotation: siteRef.current?.rotation ?? 0 }));
    }
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(el.current!);
    return () => { ro.disconnect(); m.remove(); map.current = null; };
  }, []);

  // no pin yet: follow the authority's city
  useEffect(() => {
    if (!site && fallbackCenter && map.current) map.current.setView(fallbackCenter, 12);
  }, [fallbackCenter?.[0], fallbackCenter?.[1]]);

  // pin
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    if (!site) { marker.current?.remove(); marker.current = null; return; }
    if (!marker.current) {
      marker.current = L.marker([site.lat, site.lng], { icon: pinIcon, draggable: !!pick, keyboard: true, title: "Site" }).addTo(m);
      marker.current.on("dragend", () => {
        const p = marker.current!.getLatLng();
        cb.current?.({ lat: p.lat, lng: p.lng, rotation: siteRef.current?.rotation ?? 0 });
      });
    } else {
      marker.current.setLatLng([site.lat, site.lng]);
    }
    const key = `${site.lat.toFixed(4)},${site.lng.toFixed(4)}`;
    if (fitted.current !== key && (!plan || !fitted.current)) {
      m.setView([site.lat, site.lng], Math.max(m.getZoom(), plan ? 19 : 17));
      fitted.current = key;
    }
  }, [site?.lat, site?.lng, pick]);

  // drawing overlay at true scale
  useEffect(() => {
    const g = overlay.current;
    if (!g) return;
    g.clearLayers();
    if (!plan || !site) return;
    const P = projector(plan, site);
    const ll = (poly: Pt[]) => poly.map(P);
    L.polygon(ll(plan.plot), { color: "#FFFFFF", weight: 2, dashArray: "10 4 2 4", fill: false }).addTo(g);
    const gf = plan.floors.find((f) => f.level === 0);
    if (gf) L.polygon(ll(gf.polygon), { color: "#2FD08A", weight: 2, fillColor: "#2FD08A", fillOpacity: 0.25 }).addTo(g);
    plan.rooms.filter((r) => r.level === 0).forEach((r) => L.polygon(ll(r.polygon), { color: "#B5D8FF", weight: 1, fill: false, opacity: 0.8 }).bindTooltip(r.name, { sticky: true }).addTo(g));
    if (plan.road && plan.road.length > 1) L.polyline(plan.road.map(P), { color: "#F5A524", weight: 3, dashArray: "6 6" }).bindTooltip("Road side on the drawing").addTo(g);
    findings.filter((f) => f.status !== "PASS" && (f.level ?? 0) === 0).forEach((f) =>
      f.highlight?.forEach((poly) => L.polygon(ll(poly), { color: f.status === "FAIL" ? "#F2545B" : "#F5A524", weight: 2, fillOpacity: 0.3 }).bindTooltip(f.title).addTo(g)),
    );
    if (showFixed && fixedPlan) {
      const ff = fixedPlan.floors.find((f) => f.level === 0);
      if (ff) L.polygon(ll(ff.polygon), { color: "#5EE0A5", weight: 2.5, dashArray: "6 5", fill: false }).bindTooltip("Footprint after suggested fix").addTo(g);
    }
    const key = `plan:${site.lat.toFixed(4)},${site.lng.toFixed(4)}`;
    if (fitted.current !== key && map.current) {
      map.current.fitBounds(L.latLngBounds(ll(plan.plot)).pad(0.8), { maxZoom: 20 });
      fitted.current = key;
    }
  }, [plan, site?.lat, site?.lng, site?.rotation, findings, fixedPlan, showFixed]);

  return <div ref={el} style={{ height }} className="w-full" aria-label="Satellite map of the site" />;
}
