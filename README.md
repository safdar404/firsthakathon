# NaqshaCheck AI

Agentic pre-scrutiny of house plans against Pakistani building regulations (LDA first).
Upload a DXF, and a team of agents reads, measures, checks and explains it. A **deterministic
rules engine** gives one of three results, and an **authority officer** signs off. Every step is
written to a hash-chained audit trail.

| Pre-scrutiny result | Meaning | Officer lane |
| --- | --- | --- |
| **Compliant** | Every coded rule passes | Fast lane (SLA 3 days) |
| **Non-compliant (with reasons)** | At least one mandatory rule fails with high confidence; each failure has its clause, measured vs allowed value, location on the drawing and a fix | Objections (SLA 7 days) |
| **Needs officer review** | Missing data, low confidence, a value within tolerance of a limit, or a raster drawing | Manual review (SLA 5 days) |

Approval is a statutory act, so **the software never approves**. Only an officer can approve or
return a plan. Approving a non-compliant plan is recorded as an override with written reasons.
Approving a "needs review" plan requires a recorded check on every flagged item.

## What's new in v2

- **Lapis-night interface** drawn from Multani kashi tilework: deep lapis, kashi turquoise, saffron and pomegranate, a girih star lattice for texture, and Unbounded display type. The plan itself stays on light drafting paper.
- **Activity globe:** a canvas globe (d3-geo, offline country data) spins in, settles on Pakistan, and pulses for every checked site, coloured by result, with data lines to the processing hub. Drag to turn it. It respects reduced motion.
- **Satellite imagery in the canvas:** switch the plan canvas from Drawing to Satellite to see the plot, footprint and markup at true scale on Esri World Imagery. Rotate the drawing to match the road and save the alignment (it goes into the audit trail).
- **Site picker** on New check: jump to a scheme or click the map to pin the plot.
- **Location Agent:** checks that the pin lies inside the authority's area (approximate boundaries, see `geometry/location.py`) and flags anything outside it for the officer.
- **More authorities:** CDA, FDA, RDA and MDA applications run against the LDA demo rules and are always flagged for officer review, so you never get a false "compliant".
- **Live activity feed** and **Load demo activity** (`POST /api/demo/seed`): 12 labelled demo applications across Lahore, Islamabad, Faisalabad, Rawalpindi and Multan.

Satellite tiles load from `server.arcgisonline.com` in the browser; no API key is needed.

## Live help for visitors (text and voice)

A **Live help** button on every page opens an AI assistant:
- **Ask by typing or speaking**, in English or Urdu. Voice input and read-aloud replies use the browser's built-in speech features (Chrome or Edge recommended, no extra key). For Urdu read-aloud, the device needs an Urdu voice installed.
- **What it can do.** With an Anthropic key, Claude answers using tools: it looks up an application by its NC- number, searches the rule pack (giving the limit for the visitor's plot size), explains how the app works, and **registers complaints** with a reference number (HD-…). It never approves plans or invents fees, laws or deadlines. Without a key, offline answers cover the same ground.
- **Complaint form** and a **"check a complaint"** lookup are in the same panel.
- **Help desk page for officers:** open, in progress and resolved complaints with history. Resolving requires a note to the visitor, and every update is written to the audit trail.

## What's new in v3: AI in every layer except the verdict

- **The supervisor is Claude, using tools.** With an Anthropic key, Claude decides which specialist agent to call next. Its reasoning appears in the Agents timeline, and it writes the officer brief and the objection letter. Guardrails apply: each tool checks its prerequisites (no routing before the engine has run), only the compliance engine sets the result, and a safety net runs any mandatory step Claude skips and logs it. Without a key, the same tools run as a fixed workflow.
- **Vision Drawing Reader.** Scanned plans (PNG/JPG) and PDFs are read by a vision model into the same plan graph as DXF files. A scan can never be auto-rejected: every "fail" read from a scan becomes "likely fail", and the plan goes to an officer. Try the sample "10 marla · scanned paper plan".
- **Design-Fix Agent.** For room problems (too narrow, too small, no window), Claude proposes design changes such as moving a shared wall, enlarging a room or adding a window. The engine re-checks each one, rejects any that overlaps rooms or breaks another rule, and offers only valid options as "Apply and re-check".
- **Officer brief and objection letter** (English and Urdu), also included in the PDF report.

## Why the AI does not decide

| Layer | Uses an LLM? | Job |
| --- | --- | --- |
| Supervisor Agent | **Yes (Claude tool use)** | Chooses the next agent, writes the officer brief and the objection letter; guardrails and a safety net enforce the mandatory steps |
| Drawing Reader | DXF: no · **scans: yes (vision)** | DXF or scan → plan graph in feet; scan results always go to officer review |
| Geometry Agent | No | Shapely measurements |
| **Compliance Engine** | **No** | Coded rules → PASS / FAIL / UNSURE → verdict. Same input + same rule-pack version = same result |
| Remediation Agent | No (search + geometry) | Smallest change that passes, re-checked by the engine before it is offered |
| Design-Fix Agent | **Yes** | Proposes room-level design changes; each is re-checked by the engine and offered only if it fixes something and breaks nothing |
| Explainer Agent | Yes | English and Urdu explanation, grounded in findings; cannot change the verdict |
| Rules Assistant | Yes (RAG over rule pack) | Answers questions with clause citations |
| Rule Extraction Agent | Yes | Legal text → **draft** rules; a town planner verifies before publishing a new pack version |
| Location Agent | No | Pin inside the authority's area? Distance from the centre; outside → officer review |
| Intake + Routing | Rules | Picks the rule pack, routes to the officer queue |

With no API key, every LLM step falls back to deterministic templates and the demo still works.

## Run it

**Docker (one container, UI + API):**
```bash
cp .env.example .env        # optional: add ANTHROPIC_API_KEY or OPENAI_API_KEY (see "API keys" below)
docker compose up --build   # open http://localhost:8000
```

**VS Code (Windows):** open the project folder, then in the terminal:
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
Copy `.env.example` to `.env` and paste your key after `ANTHROPIC_API_KEY=`. Press **F5 → Run NaqshaCheck** (the main file is `run.py`) and open http://localhost:8000/docs. For the full UI, build it once: `cd frontend; npm install; npm run build`, then press F5 again.

**Development (hot reload):**
```bash
# terminal 1
pip install -r requirements.txt && cd backend && uvicorn app.main:app --reload --port 8000
# terminal 2
cd frontend && npm install && npm run dev      # http://localhost:5173 (proxies /api to :8000)
```

**Tests:** `cd backend && python -m pytest -q` (10 tests; the agent tests use scripted Claude replies, so no key or network is needed) checks the verdicts for the sample plans, that repeated
runs give identical results, that the fix passes with no new failures, the officer rules, the audit
chain, the PDF report, the chat citations and rule extraction.

## API keys

**None are required.** Without a key, the AI text steps use built-in English/Urdu templates. The verdict never uses an LLM, so it is the same either way.

| Key | Needed for | Where to get it |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` **or** `OPENAI_API_KEY` (one is enough) | Explainer Agent (EN/UR), Rules Assistant (visitor Q&A with citations), Rule Extraction Agent | console.anthropic.com · platform.openai.com |
| `OPENAI_BASE_URL` + `OPENAI_MODEL` | Optional: use any OpenAI-compatible provider (Groq, Together, OpenRouter, local) with its key in `OPENAI_API_KEY` | your provider's console |
| none | Satellite imagery (Esri World Imagery), globe, geometry, rules engine, audit trail, PDF | — |

Put keys in `.env` (local runs load it automatically) or in your host's secret settings (Render: Environment → add `ANTHROPIC_API_KEY`). `GET /api/health` shows which provider is active.

## Deploy

### Streamlit Community Cloud (Streamlit edition)

`streamlit_app.py` runs the same rule engine, agents, audit trail and help desk in a single Streamlit app. No FastAPI server or Node build is needed.

1. Go to share.streamlit.io and sign in with GitHub.
2. Click **Create app**, choose **Deploy a public app from GitHub**, and fill in: repository `safdar404/firsthakathon`, branch `main`, main file `streamlit_app.py`.
3. Under **Advanced settings**, choose Python 3.12 and paste your keys into **Secrets**:
   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   # optional: voice input (Whisper speech-to-text)
   OPENAI_API_KEY = "sk-..."
   ```
4. Click **Deploy**.

To run it locally: `pip install -r requirements.txt`, then `streamlit run streamlit_app.py`.

Differences from the React app:
- The dashboard shows an arc map instead of the 3D globe.
- Read-aloud uses a 🔊 button.
- Voice questions need `OPENAI_API_KEY`.
- On Streamlit Cloud the SQLite database is reset whenever the app restarts. Click "Add demo applications" to refill it.

### Other hosts

- **Render:** push to GitHub → New → Blueprint → this repo (`render.yaml`). Add an LLM key as a secret if you want one.
- **Any Docker host** (Railway, Fly.io, a VPS): build the `Dockerfile`, expose port 8000, mount `/data` for the SQLite database.
- To split the frontend onto Vercel or Netlify, set `VITE_API_URL` to the API URL at build time.

## DXF layer convention

Draw in feet (or set `$INSUNITS`), with these layers:

| Layer | Content |
| --- | --- |
| `PLOT` | closed polyline: plot boundary |
| `ROAD` | line along the road side (sets the front edge) |
| `FLOOR_0`, `FLOOR_1` … | closed polyline per floor footprint |
| `ROOM_0`, `ROOM_1` … | closed polyline per room, room name as text inside |
| `WINDOW` | lines on walls |
| `META` | text `STOREYS=2`, `HEIGHT=30` |

Four sample plans are generated in `backend/app/samples/` (one compliant, two non-compliant, one needing review).

## 3-minute demo

0. On **Applications**, press **Load demo activity**: the globe lights up across Pakistan and the live feed fills.
1. **Check a plan** → pick "Johar Town" on the site map → "10 marla · rear space and coverage" → Run. Watch the seven agents in the timeline.
2. Switch the canvas to **Satellite** to see the plot on the real site, then back to **Drawing**. The sheet marks the problems in red: coverage 76.9% (limit 65%) and rear space 5 ft (minimum 7 ft). Each finding cites its clause and gives a fix.
3. **Apply fix and re-check**: revision 2 is Compliant, and the Remediation Agent's fix was verified by the engine.
4. Switch **Viewing as → Authority officer** and approve. The stamp lands on the sheet and the PDF report includes the sign-off.
5. Open "1 kanal · height not annotated": it needs officer review, has an Urdu explanation, and you can ask the Rules Assistant.
6. **Audit trail → Verify the chain**. **Rule packs** → paste a clause → the agent drafts rules → a planner verifies them → a new pack version.

## Important: demo rule values

`backend/app/rules/packs/lda_residential_demo.yaml` marks which limits come from a published LDA
source (`verified`) and which are **placeholders** for the hackathon. Replace the placeholders with figures
from the gazetted LDA Building and Zoning Regulations 2019 (as amended) before any real use.
Every report lists the unverified rules it used.

## API (summary)

`POST /api/submissions` · `GET /api/submissions/{id}` · `POST /api/submissions/{id}/apply-fix` ·
`POST /api/submissions/{id}/decision` · `POST /api/submissions/{id}/chat` · `GET /api/submissions/{id}/report.pdf` ·
`GET /api/submissions/{id}/fixed.dxf` · `GET /api/audit` · `GET /api/audit/verify` · `GET /api/rulepacks` ·
`POST /api/rules/extract` · `POST /api/rules/drafts/{id}/approve`. Interactive docs at `/docs`.

## Roadmap

CDA, FDA, RDA and DHA rule packs · vector-PDF reading · a vision model for scans (still routed to review) ·
GIS plot lookup (parcel map, road width, zoning) · an integration API for LDA e-Khidmat and the Punjab E-Biz Portal · PostgreSQL + PostGIS.

Built by Muhammad Safdar and team, HIS AI Agentic Solutions.
