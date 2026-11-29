<div align="center">

# PVS-Open

**Ask your AI assistant about FDA medication safety reports — and explore the answer as a calm, visual story.**

<p>
  <a href="https://pvs-open.onrender.com"><img src="https://img.shields.io/badge/✦_Try_Live_Demo-4f46e5?style=for-the-badge" alt="Try Live Demo" /></a>
  <a href="https://github.com/seldas/PVS-Open/releases/latest/download/PVS-Open-1.0.0-win64-portable.zip"><img src="https://img.shields.io/badge/⬇_Windows_(.zip)-0f172a?style=for-the-badge" alt="Download Windows Portable ZIP" /></a>
  <a href="https://github.com/seldas/PVS-Open/releases/latest/download/pvs_open-1.0.0-py3-none-any.whl"><img src="https://img.shields.io/badge/⬇_macOS_%2F_Linux_(.whl)-334155?style=for-the-badge" alt="Download Python Wheel" /></a>
  <a href="https://github.com/seldas/PVS-Open/releases/tag/v1.0.0"><img src="https://img.shields.io/badge/Release-v1.0.0-10b981?style=for-the-badge" alt="Release v1.0.0" /></a>
</p>

<sub>Works with <strong>Antigravity</strong> · <strong>ChatGPT / Codex</strong> · <strong>Claude Desktop</strong> · <strong>Cursor</strong> · any MCP client</sub>

<br /><br />

<img src="docs/demo.gif" alt="PVS-Open visual story demo comparing Lisinopril and Losartan" width="680" />

</div>

---

<details>
<summary><strong>Overview</strong> — What PVS-Open does at a glance</summary>

<br />

Instead of digging through complicated government tables, ask a question in plain English and scroll through the answer one clear screen at a time.

| Module | What You Get |
| :--- | :--- |
| **Guided Query & Full Export** | Pre-checks hit counts and MedDRA terms before pulling data, then gives you the exact FDA API URL, a 5-row preview, and untruncated CSV / JSON downloads. |
| **Side-by-Side Comparison (VS)** | Put two medications next to each other to compare reporting patterns (ROR / PRR / IC025) and FDA product labels. |
| **Emerging Safety Radar** | Spot side effects that recently surged compared to prior years, with verifiable links back to raw openFDA JSON. |
| **Onset Timing & Patient Profile** | Inspect median days to onset, age, sex split, and common co-medications for a deduplicated cohort. |
| **Calm Visual Stories & Snapshots** | One clear idea per screen as you scroll, plus **`Save Snapshot (.html)`** to share a standalone offline webpage. |

</details>

<details>
<summary><strong>Quick Install</strong> — Windows, macOS / Linux, or Live Demo</summary>

<br />

| Option | Best For | Steps |
| :--- | :--- | :--- |
| **Live Demo** | Try right now (0 install) | Open **[pvs-open.onrender.com](https://pvs-open.onrender.com)** and tap any example. *(First visit may take ~30s to wake up.)* |
| **Windows (.zip)** | No Python required | 1. Download [`PVS-Open-1.0.0-win64-portable.zip`](https://github.com/seldas/PVS-Open/releases/latest/download/PVS-Open-1.0.0-win64-portable.zip) and unzip.<br />2. Open **`PVS-Open.exe`** — a welcome page opens in your browser.<br />3. Click your AI client to connect in 1 click, then restart that app. |
| **macOS & Linux (.whl)** | Python 3.10+, no Node.js | Run in terminal:<br />`pip install https://github.com/seldas/PVS-Open/releases/latest/download/pvs_open-1.0.0-py3-none-any.whl`<br />`pvs-open`<br />Then click your AI client on the welcome page. |

**Supported AI Clients (1-Click MCP):** `Antigravity` · `ChatGPT / Codex` · `Claude Desktop` · `Cursor` — or click **`Copy MCP Config (JSON)`** for any other MCP client.

*(Optional)* For heavy daily use, open **`⚙ Settings & Library`** in the top-right corner to add a free API key from [open.fda.gov](https://open.fda.gov/apis/authentication/) (raises quota from 1,000/day to 120,000/day).

</details>

<details>
<summary><strong>Starter Prompts</strong> — Example questions to ask in chat</summary>

<br />

Every answer includes a direct link to its interactive visual story:

| Goal | Example Prompt |
| :--- | :--- |
| **Compare two drugs** | *"Compare **Lisinopril** and **Losartan** for **Angioedema**."* |
| **Compare GLP-1s** | *"Compare **Semaglutide** and **Tirzepatide** for **Impaired gastric emptying**."* |
| **Top side effects** | *"Show me the most reported side effects for **Semaglutide** in 2025."* |
| **FDA label check** | *"Is **Pancreatitis** mentioned on the FDA label for **Semaglutide**?"* |
| **Onset timing** | *"How many days after starting **Semaglutide** is **Pancreatitis** usually reported?"* |
| **Custom filtered query** | *"Which countries reported the most **Abacavir** events in 2026?"* |
| **Track changes** | *"Check my saved study again and show what changed."* |
| **Built-in help** | *"`#PVS-Open --help` — see everything PVS-Open can do and get starter ideas."* |

</details>

<details>
<summary><strong>Changelog</strong> — v1.0.0, v0.2.0, v0.1.0</summary>

<br />

| Version | Highlights |
| :--- | :--- |
| **v1.0.0** | **Smarter API key & error handling** — Instant check when saving an openFDA API key, clear plain-English error messages, and fast failure on invalid keys instead of silent retries.<br />**Self-cleaning storage & clean shutdown** — Automatic SQLite cache cleanup on startup, plus one-click **Clear Cache** and **Stop Local Server** controls in Settings.<br />**Rock-solid port discovery** — Automatic `/api/health` identity check and `runtime.json` handoff keep the desktop launcher and AI MCP tools in sync even if port 8788 is busy.<br />**Broader, future-proof MCP setup** — 1-click connection for **Antigravity**, **ChatGPT / Codex**, **Claude Desktop**, and **Cursor**, automatic **Path Changed** reconnect warnings if you move the app folder, and **Copy MCP JSON** for any other client.<br />**Usable Saved Studies library** — Quick text filter, study type & date labels, and one-click delete right inside Settings & Library.<br />**Safer large exports & macOS / Linux wheel** — Mid-stream error markers on CSV/JSON exports, complete offline HTML snapshots across all 9 study types, and a cross-platform Python `.whl` for one-command macOS & Linux installs. |
| **v0.2.0** | **Check before you pull** — Quick pre-check for multi-filter or everyday-language questions to show hit counts, catch mismatched terms, and confirm scope.<br />**No walls of text** — Chat and page previews stay concise (at most 5 sample items).<br />**Friendly pause on huge queries** — Broad queries pause with options to narrow filters or switch to a summary.<br />**True full downloads (CSV & JSON)** — Stream every matching FDA report without silent cutoffs.<br />**Clean custom query view** — Confirmed question in plain English, exact FDA link, 5-row preview, and CSV / JSON downloads. |
| **v0.1.0** | First public release: explore public FDA medication safety reports in plain English, scroll-through visual stories, 1-click MCP setup, and `#PVS-Open --help`. |

</details>

<details>
<summary><strong>Troubleshooting</strong> — Common questions &amp; quick fixes</summary>

<br />

- **Windows shows a blue SmartScreen prompt on first launch:** Because this is a new independent open-source tool without a paid signing certificate, click **More info → Run anyway**.
- **Moved the `PVS-Open` folder and your AI assistant stopped seeing the tools:** Open `PVS-Open.exe` — any affected client will show an amber **`⚠ Path Changed — Reconnect`** badge. Click it once and restart your AI app.
- **Want to free local cache or stop the background server before updating:** Open **`⚙ Settings & Library`** in the top-right corner and click **`Clear Cache`** or **`Stop Local Server`**.

</details>

<details>
<summary><strong>For Developers</strong> — Local build &amp; packaging</summary>

<br />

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

Build the Windows portable ZIP and cross-platform Python wheel:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1
```

</details>

---

> [!IMPORTANT]
> **Public FDA Data Notice:** PVS-Open reads publicly available spontaneous reports submitted to the FDA. Public reports **cannot prove causation**, **do not measure incidence rates**, and **exclude personal clinical narratives** for patient privacy. This tool is for informational exploration only and is **not medical advice**.
