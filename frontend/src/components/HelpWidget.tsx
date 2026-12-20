import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Headset, Loader2, Mic, MicOff, Send, Square, Volume2, VolumeX, X } from "lucide-react";
import { api } from "../lib/api";
import { VerdictBadge } from "../lib/ui";

type Action = { type: "ticket" | "application"; id: string; status?: string; verdict?: any };
type Msg = { role: "user" | "assistant"; content: string; actions?: Action[]; citations?: { rule: string; clause: string }[]; engine?: string };
type Lang = "en" | "ur";

// Web Speech API (Chrome and Edge): speech-to-text in, text-to-speech out. No API key needed.
const SR: any = typeof window !== "undefined" ? (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition : null;
const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
const isUrdu = (t: string) => /[\u0600-\u06FF]/.test(t);

const GREETING: Record<Lang, string> = {
  en: "Assalam-o-alaikum! I'm the NaqshaCheck assistant. Ask me about your application, the building rules, or tell me about a problem and I'll register a complaint. You can type or press the mic and speak.",
  ur: "السلام علیکم! میں نقشہ چیک کا اسسٹنٹ ہوں۔ اپنی درخواست، تعمیراتی قواعد کے بارے میں پوچھیں یا مسئلہ بتائیں، میں شکایت درج کر دوں گا۔ لکھیں یا مائیک دبا کر بولیں۔",
};
const CHIPS: Record<Lang, string[]> = {
  en: ["How do I check my plan?", "What is the rear space for 10 marla?", "What does 'needs officer review' mean?", "I want to file a complaint"],
  ur: ["نقشہ کیسے چیک کروں؟", "دس مرلہ کے لیے پیچھے کتنی جگہ چاہیے؟", "شکایت درج کرنی ہے"],
};

function voiceFor(lang: Lang) {
  const voices = window.speechSynthesis.getVoices();
  const want = lang === "ur" ? ["ur-PK", "ur-IN", "ur"] : ["en-PK", "en-IN", "en-GB", "en-US", "en"];
  for (const w of want) {
    const v = voices.find((x) => x.lang.toLowerCase().startsWith(w.toLowerCase()));
    if (v) return v;
  }
  return null;
}

export default function HelpWidget() {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"chat" | "complaint">("chat");
  const [lang, setLang] = useState<Lang>("en");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [speakOn, setSpeakOn] = useState(true);
  const [speaking, setSpeaking] = useState(false);
  const [voiceNote, setVoiceNote] = useState("");
  const rec = useRef<any>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" }); }, [msgs, busy, interim]);
  useEffect(() => { if (canSpeak) window.speechSynthesis.getVoices(); }, []);
  useEffect(() => () => { rec.current?.abort?.(); if (canSpeak) window.speechSynthesis.cancel(); }, []);

  const speak = (t: string) => {
    if (!canSpeak) return;
    window.speechSynthesis.cancel();
    const l: Lang = isUrdu(t) ? "ur" : "en";
    const u = new SpeechSynthesisUtterance(t.replace(/\[[^\]]*\]/g, ""));
    const v = voiceFor(l);
    u.lang = v?.lang ?? (l === "ur" ? "ur-PK" : "en-US");
    if (v) u.voice = v;
    setVoiceNote(l === "ur" && !v ? "No Urdu voice is installed on this device, so the reply may not be read aloud. Windows: Settings → Time & language → Speech → add Urdu." : "");
    u.rate = 1;
    u.onstart = () => setSpeaking(true);
    u.onend = () => setSpeaking(false);
    u.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(u);
  };

  const send = async (content: string) => {
    const q = content.trim();
    if (!q || busy) return;
    const next: Msg[] = [...msgs, { role: "user", content: q }];
    setMsgs(next);
    setText("");
    setBusy(true);
    try {
      const r = await api.helpChat(next.map(({ role, content }) => ({ role, content })), lang);
      setMsgs((m) => [...m, { role: "assistant", content: r.reply, actions: r.actions, citations: r.citations, engine: r.engine }]);
      if (speakOn) speak(r.reply);
    } catch (e) {
      setMsgs((m) => [...m, { role: "assistant", content: `Sorry, the assistant is unreachable (${(e as Error).message}). Please use the complaint form.` }]);
    } finally {
      setBusy(false);
    }
  };

  const toggleMic = () => {
    if (!SR) return;
    if (listening) { rec.current?.stop(); return; }
    if (canSpeak) window.speechSynthesis.cancel();
    const r = new SR();
    r.lang = lang === "ur" ? "ur-PK" : "en-US";
    r.interimResults = true;
    r.continuous = false;
    let finalText = "";
    r.onresult = (e: any) => {
      let inter = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) finalText += t; else inter += t;
      }
      setInterim(finalText + inter);
    };
    r.onerror = (e: any) => { setVoiceNote(e.error === "not-allowed" ? "Microphone permission was blocked. Allow it in the address bar and try again." : `Voice input stopped (${e.error}).`); };
    r.onend = () => {
      setListening(false);
      setInterim("");
      if (finalText.trim()) send(finalText);
    };
    rec.current = r;
    setVoiceNote("");
    setListening(true);
    r.start();
  };

  const shown = msgs.length ? msgs : [{ role: "assistant", content: GREETING[lang] } as Msg];

  return (
    <>
      {!open && (
        <button onClick={() => setOpen(true)} className="fixed bottom-5 right-5 z-[1000] flex items-center gap-2 rounded-full bg-kashi px-4 py-3 text-sm font-semibold text-film shadow-[0_10px_30px_-8px_rgba(47,208,138,.6)] hover:bg-[#5EE0A5]" aria-label="Open live help">
          <Headset size={18} />Live help
          <span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-film opacity-50" /><span className="relative inline-flex h-2 w-2 rounded-full bg-film" /></span>
        </button>
      )}
      {open && (
        <section className="fixed bottom-4 right-4 z-[1000] flex h-[min(640px,calc(100vh-32px))] w-[min(400px,calc(100vw-32px))] flex-col overflow-hidden rounded-[10px] border border-rule bg-sheet shadow-[0_30px_80px_-20px_rgba(0,0,0,.8)]" aria-label="Live help">
          <header className="flex items-center gap-3 border-b border-rule bg-raised/60 px-4 py-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-full bg-kashi text-film"><Headset size={18} /></span>
            <div className="min-w-0 flex-1">
              <div className="text-sm font-bold">NaqshaCheck live help</div>
              <div className="flex items-center gap-1.5 text-[11px] text-kashi"><span className="h-1.5 w-1.5 rounded-full bg-kashi" />AI assistant · text and voice</div>
            </div>
            <div className="flex rounded-[4px] border border-rule p-0.5 text-xs" role="group" aria-label="Language">
              <button onClick={() => setLang("en")} className={`rounded-[3px] px-2 py-0.5 font-semibold ${lang === "en" ? "bg-kashi text-film" : "text-ink-soft"}`}>EN</button>
              <button onClick={() => setLang("ur")} className={`rounded-[3px] px-2 py-0.5 font-semibold ${lang === "ur" ? "bg-kashi text-film" : "text-ink-soft"}`}>اردو</button>
            </div>
            <button onClick={() => { setOpen(false); rec.current?.abort?.(); if (canSpeak) window.speechSynthesis.cancel(); }} aria-label="Close live help" className="text-ink-faint hover:text-ink"><X size={18} /></button>
          </header>
          <div className="flex border-b border-rule text-xs font-semibold" role="tablist">
            {(["chat", "complaint"] as const).map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`relative flex-1 py-2 ${tab === t ? "text-ink" : "text-ink-faint hover:text-ink-soft"}`}>
                {t === "chat" ? (lang === "ur" ? "سوال پوچھیں" : "Ask a question") : lang === "ur" ? "شکایت درج کریں" : "File a complaint"}
                {tab === t && <span className="absolute inset-x-6 bottom-0 h-[2px] bg-kashi" />}
              </button>
            ))}
          </div>

          {tab === "chat" ? (
            <>
              <div ref={list} className="flex-1 space-y-3 overflow-y-auto px-4 py-4" aria-live="polite">
                {shown.map((m, i) => (
                  <div key={i} className={m.role === "user" ? "flex justify-end" : ""}>
                    <div className={`max-w-[88%] rounded-[10px] px-3 py-2 text-sm leading-relaxed ${m.role === "user" ? "rounded-br-[3px] bg-kashi text-film" : "rounded-bl-[3px] border border-rule bg-film"} ${isUrdu(m.content) ? "urdu text-[14px]" : ""}`}>
                      <p className="whitespace-pre-line">{m.content}</p>
                      {m.actions?.map((a) => a.type === "ticket" ? (
                        <div key={a.id} className="mt-2 flex items-center gap-2 rounded-[6px] border border-kashi/40 bg-kashi-soft/40 px-2.5 py-2 text-xs" dir="ltr">
                          <CheckCircle2 size={14} className="text-kashi" />Complaint <span className="font-bold">{a.id}</span> registered
                        </div>
                      ) : (
                        <Link key={a.id} to={`/submissions/${a.id}`} className="mt-2 flex items-center justify-between gap-2 rounded-[6px] border border-rule bg-sheet px-2.5 py-2 text-xs hover:border-kashi" dir="ltr">
                          <span className="font-semibold">{a.id}</span><VerdictBadge v={a.verdict} />
                        </Link>
                      ))}
                      {m.role === "assistant" && i > 0 && (
                        <div className="mt-1.5 flex items-center gap-2 text-[10px] text-ink-faint" dir="ltr">
                          {canSpeak && <button onClick={() => speak(m.content)} className="flex items-center gap-1 hover:text-kashi" aria-label="Read this reply aloud"><Volume2 size={12} />Listen</button>}
                          {m.citations && m.citations.length > 0 && <span className="truncate">Sources: {m.citations.map((c) => c.clause).join("; ")}</span>}
                          {m.engine && <span className="ml-auto shrink-0">{m.engine === "offline" ? "offline answers" : "Claude"}</span>}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
                {busy && <div className="flex items-center gap-2 text-xs text-ink-faint"><Loader2 size={14} className="animate-spin" />{lang === "ur" ? "جواب تیار ہو رہا ہے" : "Assistant is answering"}</div>}
                {listening && <div className="flex justify-end"><p className={`max-w-[88%] rounded-[10px] border border-dashed border-kashi/60 px-3 py-2 text-sm text-ink-soft ${lang === "ur" ? "urdu" : ""}`}>{interim || (lang === "ur" ? "سن رہا ہوں…" : "Listening…")}</p></div>}
                {msgs.length === 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {CHIPS[lang].map((c) => (
                      <button key={c} onClick={() => (c.includes("complaint") || c.includes("شکایت") ? setTab("complaint") : send(c))} className={`rounded-full border border-rule px-3 py-1 text-xs text-ink-soft hover:border-kashi hover:text-kashi ${isUrdu(c) ? "urdu" : ""}`}>{c}</button>
                    ))}
                  </div>
                )}
              </div>
              {voiceNote && <p className="border-t border-rule bg-ochre-soft/40 px-4 py-1.5 text-[11px] text-ochre">{voiceNote}</p>}
              <form onSubmit={(e) => { e.preventDefault(); send(text); }} className="flex items-center gap-2 border-t border-rule p-3">
                {SR ? (
                  <button type="button" onClick={toggleMic} aria-label={listening ? "Stop listening" : "Speak your question"} title={listening ? "Stop" : "Speak"}
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full ${listening ? "animate-pulse bg-red text-white" : "border border-rule text-kashi hover:border-kashi"}`}>
                    {listening ? <MicOff size={17} /> : <Mic size={17} />}
                  </button>
                ) : (
                  <span title="Voice input needs Chrome or Edge" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-rule text-ink-faint opacity-50"><Mic size={17} /></span>
                )}
                <input value={text} onChange={(e) => setText(e.target.value)} placeholder={lang === "ur" ? "اپنا سوال لکھیں" : "Type your question"} className={`field rounded-full ${lang === "ur" ? "urdu py-1" : ""}`} aria-label="Your question" />
                <button className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-kashi text-film disabled:opacity-50" disabled={busy || !text.trim()} aria-label="Send"><Send size={16} /></button>
              </form>
              <div className="flex items-center justify-between border-t border-rule px-4 py-1.5 text-[11px] text-ink-faint">
                {canSpeak ? (
                  <button onClick={() => { setSpeakOn((s) => !s); if (speaking) window.speechSynthesis.cancel(); }} className="flex items-center gap-1.5 hover:text-ink">
                    {speakOn ? <Volume2 size={13} className="text-kashi" /> : <VolumeX size={13} />}{speakOn ? "Replies read aloud" : "Voice replies off"}
                  </button>
                ) : <span>Voice replies need a modern browser</span>}
                {speaking && <button onClick={() => window.speechSynthesis.cancel()} className="flex items-center gap-1 text-kashi"><Square size={11} />Stop</button>}
              </div>
            </>
          ) : (
            <ComplaintForm lang={lang} />
          )}
        </section>
      )}
    </>
  );
}

function ComplaintForm({ lang }: { lang: Lang }) {
  const ur = lang === "ur";
  const [f, setF] = useState({ name: "", contact: "", application_id: "", category: "application", description: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const [ref, setRef] = useState("");
  const [lookup, setLookup] = useState<any>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(""); setBusy(true);
    try { const t = await api.createTicket({ ...f, lang }); setDone(t.id); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  const check = async () => {
    setLookup(null);
    try { setLookup(await api.ticket(ref.trim())); } catch { setLookup({ error: ur ? "یہ ریفرنس نہیں ملا۔" : "No complaint with that reference." }); }
  };

  return (
    <div className="flex-1 overflow-y-auto p-4 text-sm">
      {done ? (
        <div className="rounded-[8px] border border-kashi/40 bg-kashi-soft/40 p-4 text-center">
          <CheckCircle2 className="mx-auto text-kashi" />
          <p className="mt-2 font-semibold">{ur ? "آپ کی شکایت درج ہو گئی" : "Your complaint is registered"}</p>
          <p className="mt-1 text-2xl font-bold" dir="ltr">{done}</p>
          <p className="mt-1 text-xs text-ink-soft">{ur ? "یہ ریفرنس نمبر محفوظ رکھیں۔ ہیلپ ڈیسک افسر رابطہ کرے گا۔" : "Keep this reference. The help desk officer will contact you."}</p>
          <button className="btn-line mt-3 text-xs" onClick={() => { setDone(null); setF({ ...f, description: "" }); }}>{ur ? "ایک اور شکایت" : "File another"}</button>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3" dir={ur ? "rtl" : "ltr"}>
          <div className="grid grid-cols-2 gap-3">
            <div><label className="label" htmlFor="c-n">{ur ? "نام" : "Your name"}</label><input id="c-n" className="field" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} /></div>
            <div><label className="label" htmlFor="c-c">{ur ? "فون یا ای میل" : "Phone or email"}</label><input id="c-c" className="field" dir="ltr" value={f.contact} onChange={(e) => setF({ ...f, contact: e.target.value })} required minLength={5} /></div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div><label className="label" htmlFor="c-a">{ur ? "درخواست نمبر (اختیاری)" : "Application no. (optional)"}</label><input id="c-a" className="field" dir="ltr" placeholder="NC-…" value={f.application_id} onChange={(e) => setF({ ...f, application_id: e.target.value })} /></div>
            <div>
              <label className="label" htmlFor="c-k">{ur ? "قسم" : "Type"}</label>
              <select id="c-k" className="field" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
                <option value="application">{ur ? "درخواست / نتیجہ" : "Application or result"}</option>
                <option value="technical">{ur ? "تکنیکی مسئلہ" : "Technical problem"}</option>
                <option value="officer">{ur ? "افسر / تاخیر" : "Officer or delay"}</option>
                <option value="fees">{ur ? "فیس" : "Fees"}</option>
                <option value="other">{ur ? "دیگر" : "Other"}</option>
              </select>
            </div>
          </div>
          <div><label className="label" htmlFor="c-d">{ur ? "مسئلہ تفصیل سے لکھیں" : "What went wrong?"}</label><textarea id="c-d" className={`field min-h-[96px] ${ur ? "urdu" : ""}`} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} required minLength={10} /></div>
          {err && <p className="text-xs text-red">{err}</p>}
          <button className="btn-ink w-full justify-center" disabled={busy}>{busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}{ur ? "شکایت جمع کریں" : "Submit complaint"}</button>
          <p className="text-[11px] text-ink-faint">{ur ? "آپ چیٹ میں بول کر بھی شکایت درج کروا سکتے ہیں۔" : "You can also tell the assistant in the chat, by text or voice, and it registers the complaint for you."}</p>
        </form>
      )}
      <div className="mt-5 border-t border-rule pt-4">
        <label className="label" htmlFor="c-r">{ur ? "شکایت کی حالت دیکھیں" : "Check a complaint"}</label>
        <div className="flex gap-2"><input id="c-r" className="field" dir="ltr" placeholder="HD-…" value={ref} onChange={(e) => setRef(e.target.value)} /><button className="btn-line text-xs" onClick={check} disabled={ref.trim().length < 5}>{ur ? "دیکھیں" : "Check"}</button></div>
        {lookup && (lookup.error ? <p className="mt-2 text-xs text-red">{lookup.error}</p> : (
          <div className="mt-2 rounded-[6px] border border-rule bg-film p-3 text-xs" dir="ltr">
            <div className="flex justify-between"><span className="font-semibold">{lookup.id}</span><span className={lookup.status === "resolved" ? "text-kashi" : lookup.status === "in_progress" ? "text-cyan" : "text-ochre"}>{lookup.status.replace("_", " ")}</span></div>
            {lookup.history?.slice(-1).map((h: any, i: number) => <p key={i} className="mt-1 text-ink-soft">{h.note || "—"} · {new Date(h.at).toLocaleString()}</p>)}
          </div>
        ))}
      </div>
    </div>
  );
}
