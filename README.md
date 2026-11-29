# PVS-Open

> [!NOTE]
> <details>
> <summary><strong>What's New — v1.0.0 (Stable Release: Built to Last)</strong></summary>
>
> <br />
>
> | Version | Highlights |
> | :--- | :--- |
> | **v1.0.0** | **Smarter API key & error handling** — Instant check when saving an openFDA API key, clear plain-English error messages, and fast failure on invalid keys instead of silent retries.<br />**Self-cleaning storage & clean shutdown** — Automatic SQLite cache cleanup on startup, plus one-click **Clear Cache** and **Stop Local Server** controls in Settings.<br />**Rock-solid port discovery** — Automatic `/api/health` identity check and `runtime.json` handoff keep the desktop launcher and AI MCP tools in sync even if port 8788 is busy.<br />**Broader, future-proof MCP setup** — 1-click connection for **Antigravity**, **ChatGPT / Codex**, **Claude Desktop**, and **Cursor**, automatic **Path Changed** reconnect warnings if you move the app folder, and **Copy MCP JSON** for any other client.<br />**Usable Saved Studies library** — Quick text filter, study type & date labels, and one-click delete right inside Settings & Library.<br />**Safer large exports & macOS / Linux wheel** — Mid-stream error markers on CSV/JSON exports, complete offline HTML snapshots across all 9 study types, and a cross-platform Python `.whl` for one-command macOS & Linux installs. |
> | **v0.2.0** | **Check before you pull** — For multi-filter or everyday-language questions, your AI now runs a quick pre-check first to show how many FDA reports match, catch mismatched wording, and confirm exact terms or brand-vs-generic scope.<br />**No walls of text** — Chat and page previews stay concise (at most 5 sample items) until you confirm the exact question.<br />**Friendly pause on huge queries** — Broad queries pause with a plain explanation so you can narrow filters, switch to a grouped summary, or explicitly confirm.<br />**True full downloads (CSV & JSON)** — Download every matching FDA report without silent cutoffs, with a quick free API key guide for large pulls (or automatic gentle pacing without a key).<br />**Clean custom query view** — One simple screen with your confirmed question in plain English, the exact FDA link used, a 5-row preview, and one-click CSV / JSON downloads. |
> | **v0.1.0** | First public release: explore public FDA medication safety reports in plain English, view calm scroll-through visual stories, connect to Antigravity or ChatGPT / Codex in one click, and type `#PVS-Open --help` for starter ideas. |
>
> </details>

**Ask your AI assistant about FDA medication safety reports — and explore the answer as a calm, visual story.**

Instead of digging through complicated government tables, simply ask a question in plain English and scroll through the answer one clear screen at a time.

<p align="center">
  <img src="docs/demo.gif" alt="PVS-Open visual story demo comparing Lisinopril and Losartan" width="640" />
</p>

<p align="center">
  <strong><a href="https://pvs-open.onrender.com">✦ Try the Live Demo</a></strong>
</p>

---

## Try It Right Now

Want to see how it feels first? Open the **[Live Demo](https://pvs-open.onrender.com)** in your browser and tap any example to scroll through a real FDA report. *(First visit may take ~30 seconds to wake up.)*

---

## Use It With Your Own AI Assistant

To ask your own questions inside **Antigravity**, **ChatGPT / Codex**, **Claude Desktop**, **Cursor**, or any other MCP-compatible client and keep a personal library of everything you explore:

### Windows (No Python Required)
1. **Download** `PVS-Open-1.0.0-win64-portable.zip` from [Releases](https://github.com/seldas/PVS-Open/releases/latest) and unzip the folder.
2. **Open `PVS-Open.exe`** — a welcome page will open in your browser.
   > *Windows tip*: Because this is a new independent project, Windows may show a blue prompt the first time you open it. Click **More info → Run anyway**.
3. **Connect your AI** — click your AI client on the welcome page (or click **Copy MCP Config (JSON)** for any other client), then restart that app.

### macOS & Linux (Python 3.10+, No Node.js Required)
Install the self-contained wheel (includes the built web interface) and launch:
```bash
pip install https://github.com/seldas/PVS-Open/releases/latest/download/pvs_open-1.0.0-py3-none-any.whl
pvs-open
```
Then click your AI client on the welcome page that opens in your browser.

*(Optional)* If you plan to ask lots of questions every day, click **`⚙ Settings & Library`** in the top-right corner to add a free key from [open.fda.gov](https://open.fda.gov/apis/authentication/).

---

## Questions You Can Ask

Once connected, just ask naturally in chat:

- *"Show me the most reported side effects for **Semaglutide** in 2025."*
- *"Compare **Lisinopril** and **Losartan** for **Angioedema**."*
- *"Compare **Semaglutide** and **Tirzepatide** for **Impaired gastric emptying**."*
- *"Is **Pancreatitis** mentioned on the FDA label for **Semaglutide**?"*
- *"How many days after starting **Semaglutide** is **Pancreatitis** usually reported?"*
- *"Which countries reported the most **Abacavir** events in 2026?"*
- *"Check my saved study again and show what changed."*
- *"`#PVS-Open --help` — see everything PVS-Open can do and get guided suggestions."*

Every answer comes with a link that opens straight to its visual story.

---

## What Makes It Nice to Use

- **One screen, one idea**: No overwhelming spreadsheets — just one clear visual per screen as you scroll.
- **Side-by-side comparisons**: Put two medications next to each other to see how their reports and FDA labels compare.
- **Easy to share**: Click **`Save Snapshot (.html)`** on any report to download a single webpage anyone can open.
- **Revisit anytime**: Your explorations are saved automatically so you can look back or check what changed later.

---

## A Quick Note on Public FDA Reports

PVS-Open looks up publicly available reports that patients, doctors, and pharmacists have sent to the FDA:

- **Not medical advice**: Public reports only show what people chose to report — they **cannot prove** that a medicine caused a side effect, and they **do not tell you** how common a side effect is. Always talk to a healthcare professional about your medications.
- **Public summaries only**: To protect patient privacy, public FDA reports do not include personal doctor notes or full case stories.

---

<details>
<summary><strong>For Developers</strong></summary>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"

cd frontend
npm install
npm run build
cd ..

.\.venv\Scripts\python.exe scripts\register_mcp.py --client antigravity
.\.venv\Scripts\python.exe -m pvs_open.cli serve
```

Build the Windows package:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1
```

</details>
