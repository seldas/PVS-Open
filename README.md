# PVS-Open

**Explore public FDA drug safety reports through natural conversation and calm, scroll-driven visual stories.**

Instead of digging through complex government dashboards or dense spreadsheets, ask your AI assistant (**Antigravity**, **Claude Desktop**, or **Cursor**) about any medication — and step through the findings one clear screen at a time.

<p align="center">
  <img src="docs/demo.gif" alt="PVS-Open Scroll Animation Demo — Lisinopril vs. Losartan for Angioedema" width="640" />
</p>

<p align="center">
  <strong><a href="https://pvs-open.onrender.com">✦ Try the Live Demo (pvs-open.onrender.com)</a></strong>
</p>

---

## Try Online (No Install)

- **Live Interactive Demo**: **[https://pvs-open.onrender.com](https://pvs-open.onrender.com)** — try curated drug comparisons and scroll-driven visual stories right in your browser. *(Hosted on a free tier; the first visit after inactivity may take ~30 seconds to wake up.)*
- **Connect Remote MCP** *(Antigravity / Cursor / Claude Code / Claude.ai / ChatGPT)*: point your AI client directly to:
  ```text
  https://pvs-open.onrender.com/mcp
  ```

---

## Or Run Locally (Keep Your Own History)

1. **Download** the latest release from [GitHub Releases](https://github.com/seldas/PVS-Open/releases/latest) and unzip it.
2. **Open `PVS-Open.exe`** — it starts silently in the background and opens the guided Welcome page in your browser.
   > *First-time Windows note*: Because PVS-Open is a new independent open-source app without a paid commercial code-signing certificate yet, Windows SmartScreen may show a blue prompt (*"Windows protected your PC"*). Click **More info → Run anyway** (all source code in this repository is open and auditable).
3. **Connect your AI** — scroll to **Step 1** on the Welcome page and click **Antigravity**, **Claude Desktop**, or **Cursor** once.
4. *(Optional)* **Raise your daily query limit** — click **`⚙ Settings & Library`** in the top-right corner anytime to paste a free API key from [open.fda.gov](https://open.fda.gov/apis/authentication/) (raises daily quota from 1,000 to 120,000 requests/day).

That's it. Next time you open your AI assistant, you can start exploring right in chat.

---

## Things You Can Ask

Try typing any of these directly into your AI assistant:

- *"Show me the most reported side effects for **Semaglutide** in 2025."*
- *"Compare **Lisinopril** vs. **Losartan** for **Angioedema**."*
- *"Compare **Semaglutide** vs. **Tirzepatide** for **Impaired gastric emptying**."*
- *"Check if **Pancreatitis** is mentioned on the FDA label for **Semaglutide**, and show the reporting ratio."*
- *"How many days after starting **Semaglutide** is **Pancreatitis** typically reported?"*
- *"Show the country breakdown of **Abacavir** reports in 2026."*
- *"Re-run my saved study and show what changed since last time."*

Every answer includes a direct link to open the interactive visual story in your browser.

---

## What the Experience Feels Like

- **One screen, one takeaway**: Each screen focuses on a single visual — a reporting ratio ring, a top-5 bar chart, or a side-by-side comparison — so you can read it at a glance and scroll smoothly to the next.
- **Head-to-head drug comparisons**: Put two drugs side by side on the same adverse event to compare reporting patterns and FDA label wording together.
- **Save & share anywhere**: Click **`Save Snapshot (.html)`** on any report to download a standalone interactive page that anyone can open in their browser.
- **Your personal library**: Every exploration is saved automatically so you can revisit past findings, compare across drugs, or click **`↻ Re-run & Diff`** later to see what changed in newer FDA data.

---

## How to Read Public FDA Data

PVS-Open uses the public **openFDA** database (FAERS spontaneous reports and FDA product labels):

- **For exploration, not medical advice**: Spontaneous reports reflect what people and healthcare professionals chose to report — they **cannot prove** that a drug caused an event and **do not measure** how often a side effect happens in the real world.
- **Structured data only**: Public FDA releases do not include free-text clinical case narratives.
- **Need specialist regulatory review?** If you are a pharmacovigilance reviewer working with internal narratives, DASR workbooks, or GxP-audited workflows, explore [**PVS**](https://github.com/seldas/PVS).

---

<details>
<summary><strong>Use with Cloud AI (ChatGPT Custom GPT / Claude.ai / Deploy Your Own)</strong></summary>

Deploy PVS-Open to **Render**, **Google Cloud Run**, **Fly.io**, or **Railway** using the included `Dockerfile` or `render.yaml`:

1. Set environment variables:
   - `PVS_OPEN_CLOUD_MODE=true`
   - `PVS_OPEN_PUBLIC_URL=https://your-service-url`
   - `OPENFDA_API_KEY=<your-free-key>`
2. Connect your cloud AI:
   - **ChatGPT Custom GPT**: Create a GPT → **Actions** → import `https://your-service-url/openapi.json`.
   - **Claude.ai / ChatGPT / Gemini CLI (Remote MCP)**: Add `https://your-service-url/mcp` as a Streamable HTTP MCP server.

</details>

<details>
<summary><strong>For Developers: Run from Source</strong></summary>

### Run from Source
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

### Build Windows Package
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1
```

</details>
