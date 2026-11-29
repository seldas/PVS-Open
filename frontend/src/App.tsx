import React, { useEffect, useRef, useState } from 'react';
import { api } from './api';
import { HealthInfo, McpClientStatus, StudyDetail, StudyMeta } from './types';

type Mode = 'disprop' | 'compare' | 'screen' | 'explore' | 'cohort';

const DEMO_PRESETS = [
  { label: 'Lisinopril vs Losartan · Angioedema', mode: 'compare' as Mode, drug: 'LISINOPRIL', drugB: 'LOSARTAN', event: 'Angioedema' },
  { label: 'Semaglutide vs Tirzepatide · Gastric Emptying', mode: 'compare' as Mode, drug: 'SEMAGLUTIDE', drugB: 'TIRZEPATIDE', event: 'Impaired gastric emptying' },
  { label: 'Semaglutide · Drug Pulse', mode: 'explore' as Mode, drug: 'SEMAGLUTIDE', drugB: '', event: '' },
];

const SAMPLE_PROMPTS = [
  'Compare Lisinopril vs. Losartan for Angioedema',
  'Show me the most reported side effects for Semaglutide in 2025',
  'Check if Pancreatitis is on the FDA label for Semaglutide and calculate ROR',
  'How many days after starting Semaglutide is Pancreatitis usually reported?',
];

function useCountUp(target: number | null | undefined, active: boolean, duration = 900): number {
  const [val, setVal] = useState(0);
  useEffect(() => {
    if (!active || target == null || Number.isNaN(target)) {
      setVal(0);
      return;
    }
    let start: number | null = null;
    let raf = 0;
    const step = (ts: number) => {
      if (start === null) start = ts;
      const p = Math.min(1, (ts - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setVal(target * eased);
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, active, duration]);
  return val;
}

function ScrollScreen({
  id,
  index,
  activeChapter,
  showNextCue,
  onNext,
  children,
}: {
  id: string;
  index: number;
  activeChapter: number;
  onVisible?: (idx: number) => void;
  showNextCue?: boolean;
  onNext?: () => void;
  children: (inView: boolean) => React.ReactNode;
}) {
  const isCurrent = index === activeChapter;
  const stateClass =
    index < activeChapter ? 'state-past' : index > activeChapter ? 'state-future' : 'state-current';

  return (
    <section id={id} className={`screen ${stateClass}`} aria-hidden={!isCurrent}>
      <div className="screen-inner">{children(isCurrent)}</div>
      {showNextCue && onNext && isCurrent && (
        <button type="button" className="scroll-cue" onClick={onNext}>
          <span>Scroll</span>
          <span>↓</span>
        </button>
      )}
    </section>
  );
}

function SignalRing({
  ror,
  ic025,
  strength,
  active,
}: {
  ror: number | null | undefined;
  ic025: number | null | undefined;
  strength?: string;
  active: boolean;
}) {
  const animRor = useCountUp(ror ?? 0, active, 950);
  const radius = 104;
  const circ = 2 * Math.PI * radius;
  const fillRatio =
    ic025 != null && ic025 > 0
      ? Math.min(1, Math.max(0.2, ic025 / 4.5))
      : ror && ror > 1
        ? Math.min(0.65, Math.log2(ror) / 6)
        : 0.1;
  const offset = circ * (1 - (active ? fillRatio : 0));
  const stroke =
    strength === 'Strong' ? 'url(#ringStrong)' : strength === 'Moderate' ? 'url(#ringMod)' : 'url(#ringSafe)';

  return (
    <div className="ring-stage">
      <svg width="260" height="260" viewBox="0 0 260 260">
        <defs>
          <linearGradient id="ringStrong" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#f43f5e" />
            <stop offset="55%" stopColor="#ec4899" />
            <stop offset="100%" stopColor="#a855f7" />
          </linearGradient>
          <linearGradient id="ringMod" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#fbbf24" />
            <stop offset="100%" stopColor="#f97316" />
          </linearGradient>
          <linearGradient id="ringSafe" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#0ea5e9" />
            <stop offset="100%" stopColor="#10b981" />
          </linearGradient>
        </defs>
        <circle cx="130" cy="130" r={radius} fill="none" stroke="rgba(15,23,42,0.07)" strokeWidth="16" />
        <circle
          className="ring-arc"
          cx="130"
          cy="130"
          r={radius}
          fill="none"
          stroke={stroke}
          strokeWidth="16"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          transform="rotate(-90 130 130)"
        />
      </svg>
      <div className="ring-center">
        <div className="ring-value">{ror != null ? `${animRor.toFixed(animRor >= 10 ? 1 : 2)}x` : '—'}</div>
        <div className="ring-sub">Reporting Ratio</div>
      </div>
    </div>
  );
}

/* Conservative, public-safe badges */
function StrengthBadge({ strength }: { strength?: string }) {
  if (strength === 'Strong') return <span className="pill-badge pill-rose">Elevated Reporting Pattern</span>;
  if (strength === 'Moderate') return <span className="pill-badge pill-amber">Moderately Elevated Pattern</span>;
  return <span className="pill-badge pill-emerald">Within Background Range</span>;
}

function LabelBadge({ status }: { status?: string | null }) {
  if (!status || status === 'NOT_CHECKED') return null;
  if (status === 'UNLABELED') return <span className="pill-badge pill-rose">Not Matched in Label Text</span>;
  if (status === 'BOXED_WARNING') return <span className="pill-badge pill-amber">Boxed Warning in Label</span>;
  if (status.startsWith('LABELED')) return <span className="pill-badge pill-emerald">Mentioned in FDA Label</span>;
  return null;
}

function ScrollBars({
  items,
  labelKey,
  active,
  maxItems = 5,
  onPick,
}: {
  items: Array<Record<string, any>>;
  labelKey: string;
  active: boolean;
  maxItems?: number;
  onPick?: (name: string) => void;
}) {
  const sliced = items.slice(0, maxItems);
  const maxVal = Math.max(1, ...sliced.map((x) => Number(x.count || 0)));

  return (
    <div className="bars-stage">
      {sliced.map((row, i) => {
        const label = String(row[labelKey]);
        const count = Number(row.count || 0);
        const pct = Math.max(5, Math.round((count / maxVal) * 100));
        return (
          <div
            key={`${label}-${i}`}
            className={`bar-row ${onPick ? 'clickable' : ''}`}
            onClick={() => onPick?.(label)}
          >
            <div className="bar-head">
              <span>{label}</span>
              <span style={{ color: 'var(--text-dim)', fontVariantNumeric: 'tabular-nums' }}>
                {count.toLocaleString()}
              </span>
            </div>
            <div className="bar-track">
              <div className="bar-fill" style={{ width: active ? `${pct}%` : '0%' }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function GiantNumber({ value, suffix = '', active }: { value: number | null | undefined; suffix?: string; active: boolean }) {
  const anim = useCountUp(value ?? 0, active, 900);
  if (value == null) return <div className="display-giant">—</div>;
  return (
    <div className="display-giant">
      {Math.round(anim).toLocaleString()}
      {suffix}
    </div>
  );
}

function CountNum({
  value,
  active,
  decimals = 0,
}: {
  value: number | null | undefined;
  active: boolean;
  decimals?: number;
}) {
  const anim = useCountUp(value ?? 0, active, 950);
  if (value == null) return <>—</>;
  if (decimals > 0) return <>{anim.toFixed(decimals)}</>;
  return <>{Math.round(anim).toLocaleString()}</>;
}

function PublicDisclaimerFooter() {
  return (
    <p style={{ fontSize: 12, color: 'var(--text-muted)', maxWidth: 560, margin: '8px 0 0' }}>
      Informational public openFDA FAERS data — spontaneous reports do not establish causation or incidence rate and are
      not medical advice.
    </p>
  );
}

function clientDisplayName(client: string): string {
  if (client === 'codex') return 'ChatGPT / Codex';
  if (client === 'antigravity') return 'Antigravity';
  if (client === 'claude_desktop') return 'Claude Desktop';
  if (client === 'cursor') return 'Cursor';
  return client.charAt(0).toUpperCase() + client.slice(1);
}

function studyTypeLabel(studyType: string): string {
  const map: Record<string, string> = {
    drug_comparison: 'Compare',
    disproportionality: 'Signal',
    signal_screening: 'Screen',
    drug_exploration: 'Drug',
    event_exploration: 'Event',
    cohort_analysis: 'Cohort',
    emerging_signals: 'Radar',
    temporal_diff: 'Diff',
    custom_query: 'Query',
  };
  return map[studyType] || studyType;
}

function formatBytes(bytes: number | undefined): string {
  if (bytes == null || Number.isNaN(bytes)) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function App() {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [studies, setStudies] = useState<StudyMeta[]>([]);
  const [mcpClients, setMcpClients] = useState<McpClientStatus[]>([]);
  const [mcpConfigJson, setMcpConfigJson] = useState<string | null>(null);
  const [copiedMcpConfig, setCopiedMcpConfig] = useState(false);
  const [mcpToast, setMcpToast] = useState<string | null>(null);
  const [libraryQuery, setLibraryQuery] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [apiKeyStatus, setApiKeyStatus] = useState<{
    hasKey: boolean;
    masked: string | null;
    cloudMode: boolean;
    mcpEndpoint: string;
    openapiUrl: string;
    chatgptGptUrl: string | null;
  }>({
    hasKey: false,
    masked: null,
    cloudMode: false,
    mcpEndpoint: '',
    openapiUrl: '',
    chatgptGptUrl: null,
  });
  const [apiKeyToast, setApiKeyToast] = useState<string | null>(null);
  const [apiKeyError, setApiKeyError] = useState(false);
  const [apiKeySaving, setApiKeySaving] = useState(false);
  const [maintenanceToast, setMaintenanceToast] = useState<string | null>(null);
  const [confirmShutdown, setConfirmShutdown] = useState(false);
  const [serverStopped, setServerStopped] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState<string | null>(null);
  const [activeStudy, setActiveStudy] = useState<StudyDetail | null>(null);
  const [activeChapter, setActiveChapter] = useState(0);
  const [scrollPct, setScrollPct] = useState(0);
  const [modalOpen, setModalOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pendingLargeDownload, setPendingLargeDownload] = useState<'csv' | 'json' | null>(null);
  const [downloadNotice, setDownloadNotice] = useState<string | null>(null);

  async function refresh(selectId?: string) {
    const [h, list, mcpInfo, cfg] = await Promise.all([
      api.health(),
      api.listStudies(),
      api.mcpStatus(),
      api.getSettings(),
    ]);
    setHealth(h);
    setStudies(list.studies);
    setMcpClients(mcpInfo.clients);
    setMcpConfigJson(mcpInfo.config_json ?? null);
    setApiKeyStatus({
      hasKey: cfg.has_openfda_api_key,
      masked: cfg.masked_key,
      cloudMode: cfg.cloud_mode,
      mcpEndpoint: cfg.mcp_endpoint,
      openapiUrl: cfg.openapi_url,
      chatgptGptUrl: cfg.chatgpt_gpt_url,
    });
    // Only auto-load a study when explicitly deep-linked (?study=...) or requested via selectId.
    // Opening "/" directly (e.g. double-clicking PVS-Open.exe) always shows the Welcome onboarding flow.
    const targetId = selectId || new URLSearchParams(window.location.search).get('study');
    if (targetId) {
      try {
        const detail = await api.getStudy(targetId);
        setActiveStudy(detail);
        setActiveChapter(0);
      } catch {
        setActiveStudy(null);
      }
    } else {
      setActiveStudy(null);
      setActiveChapter(0);
    }
  }

  useEffect(() => {
    refresh().catch((e) => setError(String(e)));
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        api.listStudies().then((list) => setStudies(list.studies)).catch(() => {});
        api.health().then((h) => setHealth(h)).catch(() => {});
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, []);

  async function runQuery(m: Mode, d: string, ev: string, dB = '') {
    setModalOpen(false);
    setLoading(true);
    setError(null);
    const filters = {
      date_from: null,
      date_to: null,
      suspect_only: true,
      serious_only: false,
    };

    try {
      let detail: StudyDetail;
      if (m === 'compare') {
        detail = await api.compareDrugs({ drug_a: d, drug_b: dB, event_pt: ev, ...filters, include_label_check: true });
      } else if (m === 'disprop') {
        detail = await api.disproportionality({ drug: d, event_pt: ev, ...filters, include_label_check: true });
      } else if (m === 'screen') {
        detail = await api.screenSignals({ drug: d, ...filters, top_n: 6, check_labels: true });
      } else if (m === 'explore') {
        detail = await api.exploreDrug({ drug: d, ...filters, top_n: 8 });
      } else {
        detail = await api.cohort({ drug: d, event_pt: ev || null, ...filters, max_cases: 120 });
      }
      setActiveStudy(detail);
      setActiveChapter(0);
      window.history.replaceState(null, '', `/?study=${encodeURIComponent(detail.id)}`);
      scrollRef.current?.scrollTo({ top: 0, behavior: 'auto' });
      await refresh(detail.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleRerunDiff() {
    if (!activeStudy) return;
    setLoading(true);
    setError(null);
    try {
      const diffStudy = await api.rerunDiff(activeStudy.id);
      setActiveStudy(diffStudy);
      setActiveChapter(0);
      window.history.replaceState(null, '', `/?study=${encodeURIComponent(diffStudy.id)}`);
      scrollRef.current?.scrollTo({ top: 0, behavior: 'auto' });
      await refresh(diffStudy.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleSaveApiKey(e: React.FormEvent) {
    e.preventDefault();
    setApiKeySaving(true);
    setApiKeyError(false);
    setApiKeyToast(null);
    try {
      const res = await api.saveApiKey(apiKeyInput.trim() || null);
      setApiKeyStatus((prev) => ({ ...prev, hasKey: res.has_openfda_api_key, masked: res.masked_key }));
      setApiKeyInput('');
      setApiKeyToast(
        res.has_openfda_api_key
          ? res.verified
            ? 'API key verified and saved! Quota is now 120,000 requests/day.'
            : res.message || 'API key saved! Both the Web Companion and MCP tools now use 120,000 requests/day.'
          : 'API key cleared (using default 1,000 requests/day quota).',
      );
    } catch (err) {
      setApiKeyError(true);
      setApiKeyToast(err instanceof Error ? err.message : String(err));
    } finally {
      setApiKeySaving(false);
    }
  }

  async function handleClearApiKey() {
    setApiKeyError(false);
    try {
      const res = await api.saveApiKey(null);
      setApiKeyStatus((prev) => ({ ...prev, hasKey: res.has_openfda_api_key, masked: res.masked_key }));
      setApiKeyInput('');
      setApiKeyToast('API key removed (using default 1,000 requests/day quota).');
    } catch (err) {
      setApiKeyError(true);
      setApiKeyToast(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleClearCache() {
    try {
      const res = await api.clearCache();
      setMaintenanceToast(
        `Cleared ${res.cleared_entries.toLocaleString()} cached responses. Local DB is now ${formatBytes(res.db_size_bytes)}.`,
      );
      const h = await api.health();
      setHealth(h);
    } catch (err) {
      setMaintenanceToast(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleShutdownServer() {
    try {
      await api.shutdownServer();
      setServerStopped(true);
      setConfirmShutdown(false);
      setMaintenanceToast('Local server stopped. You can close this tab or safely replace PVS-Open.exe.');
    } catch (err) {
      setMaintenanceToast(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleRegisterMcp(clientName: string) {
    try {
      const res = await api.registerMcp(clientName);
      const label = clientDisplayName(res.client);
      setMcpToast(`Connected to ${label}! Restart ${label} to activate openFDA tools.`);
      const mcpInfo = await api.mcpStatus();
      setMcpClients(mcpInfo.clients);
      setMcpConfigJson(mcpInfo.config_json ?? null);
    } catch (err) {
      setMcpToast(err instanceof Error ? err.message : String(err));
    }
  }

  async function handleCopyMcpConfig() {
    if (!mcpConfigJson) return;
    try {
      await navigator.clipboard.writeText(mcpConfigJson);
      setCopiedMcpConfig(true);
      setMcpToast('Copied MCP JSON config! Paste it into any MCP-compatible AI client.');
      window.setTimeout(() => setCopiedMcpConfig(false), 2200);
    } catch {
      setMcpToast('Could not copy automatically. Please copy from Settings & Library.');
    }
  }

  async function handleDeleteStudy(id: string) {
    try {
      await api.deleteStudy(id);
      setStudies((prev) => prev.filter((s) => s.id !== id));
      if (activeStudy?.id === id) {
        setActiveStudy(null);
        setActiveChapter(0);
        window.history.replaceState(null, '', '/');
      }
      const h = await api.health();
      setHealth(h);
    } catch (err) {
      setMaintenanceToast(err instanceof Error ? err.message : String(err));
    }
  }

  async function openStudy(id: string) {
    setModalOpen(false);
    setLoading(true);
    setError(null);
    try {
      const detail = await api.getStudy(id);
      setActiveStudy(detail);
      setActiveChapter(0);
      window.history.replaceState(null, '', `/?study=${encodeURIComponent(id)}`);
      scrollRef.current?.scrollTo({ top: 0, behavior: 'auto' });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  const wheelLockRef = useRef<number>(0);
  const touchStartYRef = useRef<number | null>(null);

  const chapterCount = !activeStudy
    ? 3
    : activeStudy.study_type === 'custom_query'
      ? 1
      : activeStudy.study_type === 'signal_screening'
        ? 1 + Math.min(6, (activeStudy.payload.signals || []).length)
        : activeStudy.study_type === 'temporal_diff'
          ? 3
          : 4;

  function jumpTo(idx: number) {
    const clamped = Math.max(0, Math.min(chapterCount - 1, idx));
    setActiveChapter(clamped);
    setScrollPct(chapterCount <= 1 ? 100 : Math.round((clamped / (chapterCount - 1)) * 100));
  }

  useEffect(() => {
    setScrollPct(chapterCount <= 1 ? 100 : Math.round((activeChapter / (chapterCount - 1)) * 100));
  }, [activeChapter, chapterCount]);

  useEffect(() => {
    setPendingLargeDownload(null);
    setDownloadNotice(null);
  }, [activeStudy?.id]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (modalOpen) return;
      if (e.key === 'ArrowDown' || e.key === 'PageDown' || e.key === ' ') {
        e.preventDefault();
        jumpTo(activeChapter + 1);
      } else if (e.key === 'ArrowUp' || e.key === 'PageUp') {
        e.preventDefault();
        jumpTo(activeChapter - 1);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeChapter, chapterCount, modalOpen]);

  const canRerunDiff =
    activeStudy && (activeStudy.study_type === 'disproportionality' || activeStudy.study_type === 'drug_exploration');

  const moodColors: [string, string] = (() => {
    if (activeChapter % 3 === 1) return ['#fecdd3', '#ddd6fe'];
    if (activeChapter % 3 === 2) return ['#bae6fd', '#c7d2fe'];
    return ['#ddd6fe', '#fbcfe8'];
  })();

  return (
    <div style={{ ['--mood-a' as any]: moodColors[0], ['--mood-b' as any]: moodColors[1] }}>
      <div className="scroll-progress" style={{ width: `${Math.max(4, scrollPct)}%` }} />
      <div className="aurora-layer">
        <div
          className="orb orb-a"
          style={{ transform: `translate3d(${activeChapter * 18}px, ${activeChapter * -22}px, 0)` }}
        />
        <div
          className="orb orb-b"
          style={{ transform: `translate3d(${activeChapter * -22}px, ${activeChapter * 18}px, 0)` }}
        />
      </div>

      {/* Minimal Floating Top HUD */}
      <div className="hud-top">
        <button
          type="button"
          className="brand-pill"
          style={{ cursor: 'pointer' }}
          onClick={() => {
            setActiveStudy(null);
            setActiveChapter(0);
            window.history.replaceState(null, '', '/');
          }}
          title="Return to Welcome & Setup"
        >
          <span className="brand-dot">PV</span>
          <span>PVS-Open</span>
        </button>
        <div className="hud-actions">
          {canRerunDiff && (
            <button type="button" className="hud-btn" onClick={handleRerunDiff} title="Re-run against live openFDA & compare changes">
              ↻ Re-run & Diff
            </button>
          )}
          {activeStudy && (
            <a className="hud-btn" href={`/api/studies/${activeStudy.id}/export?fmt=html`} title="Download standalone offline HTML snapshot">
              Save Snapshot (.html)
            </a>
          )}
          {apiKeyStatus.cloudMode ? (
            <a
              className="hud-btn hud-btn-primary"
              href="https://github.com/seldas/PVS-Open/releases/latest"
              target="_blank"
              rel="noreferrer"
            >
              Download for AI MCP →
            </a>
          ) : (
            <button type="button" className="hud-btn hud-btn-primary" onClick={() => setModalOpen(true)}>
              ⚙ Settings & Library ({health?.workspace.total_studies ?? 0})
            </button>
          )}
        </div>
      </div>

      {/* Right-Side Chapter Dots */}
      {chapterCount > 1 && !loading && (
        <nav className="chapter-nav" aria-label="Story chapters">
          {Array.from({ length: chapterCount }).map((_, idx) => (
            <button
              key={idx}
              type="button"
              className={`chapter-dot ${activeChapter === idx ? 'active' : ''}`}
              onClick={() => jumpTo(idx)}
              aria-label={`Go to screen ${idx + 1}`}
            />
          ))}
        </nav>
      )}

      {/* Full-Screen Cinematic Deck Stage */}
      <div
        className="scroll-container"
        ref={scrollRef}
        onWheel={(e) => {
          if (modalOpen || Math.abs(e.deltaY) < 18) return;
          const now = Date.now();
          if (now - wheelLockRef.current < 950) return;
          wheelLockRef.current = now;
          jumpTo(e.deltaY > 0 ? activeChapter + 1 : activeChapter - 1);
        }}
        onTouchStart={(e) => {
          touchStartYRef.current = e.touches[0]?.clientY ?? null;
        }}
        onTouchEnd={(e) => {
          if (touchStartYRef.current == null) return;
          const dy = touchStartYRef.current - (e.changedTouches[0]?.clientY ?? touchStartYRef.current);
          touchStartYRef.current = null;
          if (Math.abs(dy) > 40) {
            jumpTo(dy > 0 ? activeChapter + 1 : activeChapter - 1);
          }
        }}
      >
        {loading ? (
          <section className="screen state-current">
            <div className="screen-inner">
              <div className="radar-spin" />
              <div className="kicker">Live openFDA Query</div>
              <p className="lead-line">Scanning public FAERS reports...</p>
            </div>
          </section>
        ) : error ? (
          <section className="screen state-current">
            <div className="screen-inner">
              <span className="pill-badge pill-rose">Query Notice</span>
              <p className="lead-line">{error}</p>
              <button type="button" className="hud-btn hud-btn-primary" onClick={() => setModalOpen(true)}>
                Try Another Query
              </button>
            </div>
          </section>
        ) : !activeStudy ? (
          <>
            {/* WELCOME SCREEN 1: Intro (Local Onboarding OR Stateless Cloud Demo) */}
            <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
              {() => (
                <>
                  <span className="pill-badge pill-cyan">
                    {apiKeyStatus.cloudMode ? 'Live Interactive Demo' : 'Welcome to PVS-Open'}
                  </span>
                  <h1 className="display-title">Ask Your AI.<br />Scroll the Story.</h1>
                  <p className="lead-line">
                    Explore public FDA drug safety reports through natural conversation and calm, one-glance visual screens.
                  </p>
                  {apiKeyStatus.cloudMode ? (
                    <>
                      <div className="preset-grid" style={{ justifyContent: 'center' }}>
                        {DEMO_PRESETS.map((p) => (
                          <button
                            key={p.label}
                            type="button"
                            className="chip-btn"
                            onClick={() => runQuery(p.mode, p.drug, p.event, p.drugB)}
                          >
                            ✦ {p.label}
                          </button>
                        ))}
                      </div>
                      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                        <a
                          className="hud-btn hud-btn-primary"
                          href="https://github.com/seldas/PVS-Open/releases/latest"
                          target="_blank"
                          rel="noreferrer"
                        >
                          Download Local App for AI MCP →
                        </a>
                        <button type="button" className="hud-btn" onClick={() => jumpTo(1)}>
                          How It Works ↓
                        </button>
                      </div>
                    </>
                  ) : (
                    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                      <button type="button" className="hud-btn hud-btn-primary" onClick={() => jumpTo(1)}>
                        Step 1: Connect Your AI ↓
                      </button>
                      {studies.length > 0 && (
                        <button type="button" className="hud-btn" onClick={() => setModalOpen(true)}>
                          Open Saved Studies ({studies.length})
                        </button>
                      )}
                    </div>
                  )}
                </>
              )}
            </ScrollScreen>

            {/* WELCOME SCREEN 2: 1-Click Local MCP or Cloud Remote Endpoints */}
            <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
              {() =>
                apiKeyStatus.cloudMode ? (
                  <>
                    <div className="kicker">Use With Your Own AI</div>
                    <h2 className="display-title" style={{ fontSize: 'clamp(30px, 5vw, 48px)' }}>
                      Run Locally With MCP
                    </h2>
                    <p className="lead-line">
                      This online page is a live preview. To ask any openFDA question inside{' '}
                      <strong>Antigravity or ChatGPT / Codex</strong> and save your own private
                      study library, download the local app.
                    </p>
                    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                      <a
                        className="hud-btn hud-btn-primary"
                        href="https://github.com/seldas/PVS-Open/releases/latest"
                        target="_blank"
                        rel="noreferrer"
                      >
                        Download PVS-Open (GitHub Releases) →
                      </a>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="kicker">Step 1 of 2 · Connect MCP</div>
                    <h2 className="display-title" style={{ fontSize: 'clamp(30px, 5vw, 48px)' }}>
                      Link Your AI Assistant
                    </h2>
                    <p className="lead-line">
                      Click once to connect PVS-Open to your desktop AI tool, then restart that app to enable live FDA queries.
                    </p>
                    <div className="trio-grid" style={{ maxWidth: 640, gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))' }}>
                      {mcpClients.map((c) => {
                        const isDrift = Boolean(c.registered && c.path_mismatch);
                        return (
                          <button
                            key={c.client}
                            type="button"
                            className="trio-card"
                            style={{
                              cursor: 'pointer',
                              borderColor: isDrift ? '#f59e0b' : c.registered ? '#10b981' : undefined,
                              transition: 'transform 0.2s ease, border-color 0.2s ease',
                            }}
                            onClick={() => handleRegisterMcp(c.client)}
                          >
                            <div style={{ fontSize: 17, fontWeight: 700, color: 'var(--text)' }}>
                              {clientDisplayName(c.client)}
                            </div>
                            <div style={{ marginTop: 10 }}>
                              <span
                                className={`pill-badge ${
                                  isDrift ? 'pill-amber' : c.registered ? 'pill-emerald' : 'pill-cyan'
                                }`}
                              >
                                {isDrift
                                  ? '⚠ Path Changed — Reconnect'
                                  : c.registered
                                    ? '✓ Connected'
                                    : '+ Connect (1-Click)'}
                              </span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                    {mcpConfigJson && (
                      <div style={{ marginTop: 8 }}>
                        <button type="button" className="hud-btn" onClick={handleCopyMcpConfig}>
                          {copiedMcpConfig ? '✓ Copied MCP Config (JSON)' : 'Copy MCP Config (JSON) for Other Clients'}
                        </button>
                      </div>
                    )}
                    {mcpToast && (
                      <div style={{ fontSize: 13.5, fontWeight: 600, color: 'var(--indigo)' }}>{mcpToast}</div>
                    )}
                  </>
                )
              }
            </ScrollScreen>

            {/* WELCOME SCREEN 3: How to Use in AI Chat */}
            <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter}>
              {() => (
                <>
                  <div className="kicker">Step 2 of 2 · Start Asking</div>
                  <h2 className="display-title" style={{ fontSize: 'clamp(30px, 5vw, 48px)' }}>
                    Try Asking in Chat
                  </h2>
                  <p className="lead-line">
                    Copy any prompt below into Antigravity or ChatGPT / Codex — every answer returns a direct link straight to its visual story.
                  </p>
                  <div className="bars-stage" style={{ gap: 10, padding: 18 }}>
                    {SAMPLE_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        className="chip-btn"
                        style={{
                          textAlign: 'left',
                          padding: '11px 14px',
                          borderRadius: 12,
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: 12,
                          fontSize: 13.5,
                        }}
                        onClick={() => {
                          navigator.clipboard?.writeText(prompt).catch(() => {});
                          setCopiedPrompt(prompt);
                          setTimeout(() => setCopiedPrompt(null), 2000);
                        }}
                      >
                        <span>“{prompt}”</span>
                        <span style={{ color: 'var(--indigo)', fontWeight: 600, flexShrink: 0 }}>
                          {copiedPrompt === prompt ? 'Copied ✓' : 'Copy'}
                        </span>
                      </button>
                    ))}
                  </div>
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                    <button
                      type="button"
                      className="hud-btn hud-btn-primary"
                      onClick={() => runQuery('compare', 'LISINOPRIL', 'Angioedema', 'LOSARTAN')}
                    >
                      Or Run a Live Demo Here →
                    </button>
                  </div>
                  <PublicDisclaimerFooter />
                </>
              )}
            </ScrollScreen>
          </>
        ) : (
          <>
            {/* 0) HEAD-TO-HEAD DRUG COMPARISON (VS) STORY */}
            {activeStudy.study_type === 'drug_comparison' && (() => {
              const p = activeStudy.payload;
              const comp = p.comparison || {};
              const ra = p.result_a || {};
              const rb = p.result_b || {};
              const ova = ra.overall || {};
              const ovb = rb.overall || {};
              const lca = ra.label_check || {};
              const lcb = rb.label_check || {};
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {() => (
                      <>
                        <span className="pill-badge pill-cyan">Head-to-Head Comparison</span>
                        <div className="kicker">{p.drug_a} vs. {p.drug_b}</div>
                        <h1 className="display-title">{p.event_pt}</h1>
                        <p className="lead-line">
                          {comp.higher_drug && comp.higher_multiplier
                            ? `${comp.higher_multiplier}x higher reporting ratio observed in ${comp.higher_drug}.`
                            : 'Side-by-side public openFDA FAERS reporting comparison.'}
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Reporting Ratio Duel</div>
                        <div className="vs-grid">
                          <div className="vs-card">
                            <div className="kicker">{p.drug_a}</div>
                            <SignalRing ror={ova.ror} ic025={ova.ic025} strength={ova.signal_strength} active={inView} />
                            <StrengthBadge strength={ova.signal_strength} />
                          </div>
                          <div className="vs-badge">VS</div>
                          <div className="vs-card">
                            <div className="kicker">{p.drug_b}</div>
                            <SignalRing ror={ovb.ror} ic025={ovb.ic025} strength={ovb.signal_strength} active={inView} />
                            <StrengthBadge strength={ovb.signal_strength} />
                          </div>
                        </div>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(3)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Side-by-Side Numbers</div>
                        <div className="vs-grid">
                          <div className="vs-card">
                            <div className="kicker">{p.drug_a}</div>
                            <div className="trio-num"><CountNum value={comp.cases_a} active={inView} /></div>
                            <div className="trio-lbl">Matched Reports</div>
                            <div style={{ fontSize: 13, color: 'var(--text-dim)' }}>
                              95% CI: {ova.ror_ci_95?.[0] ?? '—'}–{ova.ror_ci_95?.[1] ?? '—'} · IC025: {ova.ic025 ?? '—'}
                            </div>
                          </div>
                          <div className="vs-badge">VS</div>
                          <div className="vs-card">
                            <div className="kicker">{p.drug_b}</div>
                            <div className="trio-num"><CountNum value={comp.cases_b} active={inView} /></div>
                            <div className="trio-lbl">Matched Reports</div>
                            <div style={{ fontSize: 13, color: 'var(--text-dim)' }}>
                              95% CI: {ovb.ror_ci_95?.[0] ?? '—'}–{ovb.ror_ci_95?.[1] ?? '—'} · IC025: {ovb.ic025 ?? '—'}
                            </div>
                          </div>
                        </div>
                        <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: 0 }}>
                          Differences reflect spontaneous reporting patterns and may be influenced by under-reporting or switching bias.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-3" index={3} activeChapter={activeChapter}>
                    {() => (
                      <>
                        <div className="kicker">FDA Product Label Comparison</div>
                        <div className="vs-grid">
                          <div className="vs-card">
                            <div className="kicker">{p.drug_a}</div>
                            <LabelBadge status={lca.labeled_status} />
                            <div style={{ fontSize: 12.5, color: 'var(--text-dim)' }}>
                              {(lca.matched_sections || []).slice(0, 3).join(', ') || 'No direct match'}
                            </div>
                          </div>
                          <div className="vs-badge">VS</div>
                          <div className="vs-card">
                            <div className="kicker">{p.drug_b}</div>
                            <LabelBadge status={lcb.labeled_status} />
                            <div style={{ fontSize: 12.5, color: 'var(--text-dim)' }}>
                              {(lcb.matched_sections || []).slice(0, 3).join(', ') || 'No direct match'}
                            </div>
                          </div>
                        </div>
                        <div style={{ display: 'flex', gap: 10, marginTop: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
                          <a className="hud-btn hud-btn-primary" href={`/api/studies/${activeStudy.id}/export?fmt=html`}>
                            Save Comparison Snapshot (.html)
                          </a>
                          <button type="button" className="hud-btn" onClick={() => setModalOpen(true)}>
                            Compare Other Drugs
                          </button>
                        </div>
                        <PublicDisclaimerFooter />
                      </>
                    )}
                  </ScrollScreen>
                </>
              );
            })()}

            {/* 1) SINGLE AE PATTERN STORY */}
            {activeStudy.study_type === 'disproportionality' && (() => {
              const ov = activeStudy.payload.overall || {};
              const c = ov.contingency || {};
              const lc = activeStudy.payload.label_check;
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {() => (
                      <>
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
                          <StrengthBadge strength={ov.signal_strength} />
                          <LabelBadge status={lc?.labeled_status} />
                        </div>
                        <div className="kicker">{activeStudy.drug}</div>
                        <h1 className="display-title">{activeStudy.event_pt}</h1>
                        <p className="lead-line">
                          Public openFDA FAERS snapshot across {Number(c.N || 0).toLocaleString()} spontaneous reports.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Reporting Ratio (ROR)</div>
                        <SignalRing ror={ov.ror} ic025={ov.ic025} strength={ov.signal_strength} active={inView} />
                        <p className="lead-line">
                          {ov.ror
                            ? `Reported ${ov.ror}x more frequently than background (95% CI: ${ov.ror_ci_95?.[0]}–${ov.ror_ci_95?.[1]}).`
                            : 'Insufficient paired reports to compute a stable reporting ratio.'}
                        </p>
                        <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: 0 }}>
                          Spontaneous reporting ratio reflects reporting frequency, not proven causation or incidence rate.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(3)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Key Numbers</div>
                        <div className="trio-grid">
                          <div className="trio-card">
                            <div className="trio-num"><CountNum value={c.a} active={inView} /></div>
                            <div className="trio-lbl">Matched Reports</div>
                            <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6 }}>
                              vs. {ov.expected != null ? Number(ov.expected).toLocaleString() : '—'} expected
                            </div>
                          </div>
                          <div className="trio-card">
                            <div className="trio-num"><CountNum value={ov.ic025} decimals={2} active={inView} /></div>
                            <div className="trio-lbl">WHO IC025</div>
                            <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6 }}>
                              &gt; 0 flags elevated pattern
                            </div>
                          </div>
                          <div className="trio-card">
                            <div className="trio-num"><CountNum value={ov.prr} decimals={2} active={inView} /></div>
                            <div className="trio-lbl">PRR Score</div>
                            <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6 }}>
                              ≥ 2 with Chi² ≥ 4 flags pattern
                            </div>
                          </div>
                        </div>
                        <p className="lead-line" style={{ fontSize: 15 }}>
                          Expected by chance: <strong>{ov.expected != null ? Number(ov.expected).toLocaleString() : '—'}</strong> · Yates Chi² ={' '}
                          <strong>{ov.chi2_yates != null ? Number(ov.chi2_yates).toLocaleString() : '—'}</strong>
                        </p>
                        <p style={{ fontSize: 12.5, color: 'var(--text-muted)', maxWidth: 580, margin: '-8px 0 0' }}>
                          Expected count estimates how many reports would appear randomly; Yates Chi² (≥ 4) tests whether the gap above chance is statistically meaningful.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-3" index={3} activeChapter={activeChapter}>
                    {() => (
                      <>
                        <div className="kicker">FDA Product Label Context</div>
                        <LabelBadge status={lc?.labeled_status} />
                        {lc?.snippets?.[0] ? (
                          <div className="quote-glass">
                            <strong>{lc.snippets[0].section}:</strong> …{lc.snippets[0].excerpt}…
                          </div>
                        ) : (
                          <p className="lead-line">No exact term match found in sampled FDA SPL product label sections.</p>
                        )}
                        <div style={{ display: 'flex', gap: 10, marginTop: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
                          <button
                            type="button"
                            className="hud-btn hud-btn-primary"
                            onClick={() => runQuery('cohort', activeStudy.drug || '', activeStudy.event_pt || '')}
                          >
                            Check Onset Timing →
                          </button>
                          <a className="hud-btn" href={`/api/studies/${activeStudy.id}/export?fmt=html`}>
                            Save Offline Snapshot
                          </a>
                        </div>
                        <PublicDisclaimerFooter />
                      </>
                    )}
                  </ScrollScreen>
                </>
              );
            })()}

            {/* 2) TEMPORAL DIFF STORY */}
            {activeStudy.study_type === 'temporal_diff' && (() => {
              const p = activeStudy.payload;
              const d = p.diff || {};
              const baseDate = String(p.baseline_created_at || '').slice(0, 10);
              const curDate = String(activeStudy.created_at || '').slice(0, 10);
              const fmtDelta = (n: number | null | undefined, suffix = '') => {
                if (n == null) return '—';
                return `${n > 0 ? '+' : ''}${n}${suffix}`;
              };
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {() => (
                      <>
                        <span className="pill-badge pill-cyan">Longitudinal Snapshot Diff</span>
                        <div className="kicker">{activeStudy.drug} {activeStudy.event_pt ? `→ ${activeStudy.event_pt}` : ''}</div>
                        <h1 className="display-title">{baseDate} → {curDate}</h1>
                        <p className="lead-line">
                          Comparing your saved baseline snapshot against live openFDA FAERS data using identical filters.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
                    {() => (
                      <>
                        <div className="kicker">Observed Delta</div>
                        <div className="trio-grid">
                          <div className="trio-card">
                            <div className="trio-num">{fmtDelta(d.delta_cases)}</div>
                            <div className="trio-lbl">Δ Reports</div>
                          </div>
                          <div className="trio-card">
                            <div className="trio-num">{fmtDelta(d.delta_ror, 'x')}</div>
                            <div className="trio-lbl">Δ ROR</div>
                          </div>
                          <div className="trio-card">
                            <div className="trio-num" style={{ fontSize: 28 }}>
                              {d.label_changed ? 'Changed' : 'Unchanged'}
                            </div>
                            <div className="trio-lbl">FDA Label Text</div>
                          </div>
                        </div>
                        <p className="lead-line">
                          Baseline: {Number(d.baseline_cases || 0).toLocaleString()} reports
                          {d.baseline_ror != null ? ` (ROR ${d.baseline_ror}x)` : ''} → Current:{' '}
                          {Number(d.current_cases || 0).toLocaleString()} reports
                          {d.current_ror != null ? ` (ROR ${d.current_ror}x)` : ''}.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter}>
                    {() => (
                      <>
                        <div className="kicker">Archive & Share</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>
                          Snapshot Recorded
                        </h2>
                        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                          <a className="hud-btn hud-btn-primary" href={`/api/studies/${activeStudy.id}/export?fmt=html`}>
                            Save Diff Snapshot (.html)
                          </a>
                          <button type="button" className="hud-btn" onClick={() => setModalOpen(true)}>
                            Explore Another Drug
                          </button>
                        </div>
                        <PublicDisclaimerFooter />
                      </>
                    )}
                  </ScrollScreen>
                </>
              );
            })()}

            {/* 3) SIGNAL SCREENING STORY — ONE AE PER FULL SCREEN */}
            {activeStudy.study_type === 'signal_screening' && (() => {
              const t = activeStudy.payload.totals || {};
              const sigs: any[] = (activeStudy.payload.signals || []).slice(0, 6);
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {(inView) => (
                      <>
                        <span className="pill-badge pill-cyan">Reporting Overview</span>
                        <h1 className="display-title">{activeStudy.drug}</h1>
                        <GiantNumber value={t.positive_signals ?? 0} active={inView} />
                        <p className="lead-line">
                          elevated reporting patterns among top {t.screened_pts ?? 0} MedDRA terms. Scroll to view one
                          event per screen.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  {sigs.map((s, idx) => (
                    <ScrollScreen
                      key={s.event_pt}
                      id={`chapter-${idx + 1}`}
                      index={idx + 1}
                      activeChapter={activeChapter}
                      showNextCue={idx < sigs.length - 1}
                      onNext={() => jumpTo(idx + 2)}
                    >
                      {(inView) => (
                        <>
                          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
                            <StrengthBadge strength={s.signal_strength} />
                            <LabelBadge status={s.labeled_status} />
                          </div>
                          <div className="kicker">Pattern {idx + 1} of {sigs.length}</div>
                          <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.8vw, 48px)' }}>
                            {s.event_pt}
                          </h2>
                          <SignalRing ror={s.ror} ic025={s.ic025} strength={s.signal_strength} active={inView} />
                          <p className="lead-line">
                            {Number(s.case_count).toLocaleString()} spontaneous reports · IC025 = {s.ic025}
                          </p>
                          <button
                            type="button"
                            className="hud-btn"
                            onClick={() => runQuery('disprop', activeStudy.drug || '', s.event_pt)}
                          >
                            Inspect Label & Details →
                          </button>
                          {idx === sigs.length - 1 && <PublicDisclaimerFooter />}
                        </>
                      )}
                    </ScrollScreen>
                  ))}
                </>
              );
            })()}

            {/* 4) DRUG EXPLORATION STORY */}
            {activeStudy.study_type === 'drug_exploration' && (() => {
              const p = activeStudy.payload;
              const t = p.totals || {};
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {(inView) => (
                      <>
                        <span className="pill-badge pill-cyan">Drug Pulse</span>
                        <div className="kicker">{activeStudy.drug}</div>
                        <GiantNumber value={t.total_reports ?? 0} active={inView} />
                        <p className="lead-line">
                          spontaneous FAERS reports · {t.serious_pct ?? 0}% marked serious · {Number(t.fatal_reports || 0).toLocaleString()} fatal outcomes reported
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Most Frequently Reported</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Top 5 Events</h2>
                        <ScrollBars
                          items={p.top_reactions || []}
                          labelKey="term"
                          active={inView}
                          maxItems={5}
                          onPick={(pt) => runQuery('disprop', activeStudy.drug || '', pt)}
                        />
                        <p className="lead-line" style={{ fontSize: 13 }}>Tap any bar to view its dedicated reporting story.</p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(3)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Global Footprint</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Top Countries</h2>
                        <ScrollBars items={p.top_countries || []} labelKey="term" active={inView} maxItems={5} />
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-3" index={3} activeChapter={activeChapter}>
                    {(inView) => (
                      <>
                        <div className="kicker">Reporter Mix</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Who Submitted Reports</h2>
                        <ScrollBars items={p.reporter_qualifications || []} labelKey="label" active={inView} maxItems={4} />
                        <button
                          type="button"
                          className="hud-btn hud-btn-primary"
                          style={{ marginTop: 8 }}
                          onClick={() => runQuery('screen', activeStudy.drug || '', '')}
                        >
                          Screen Top Patterns →
                        </button>
                        <PublicDisclaimerFooter />
                      </>
                    )}
                  </ScrollScreen>
                </>
              );
            })()}

            {/* 4B) EVENT EXPLORATION STORY (REVERSE LOOKUP: EVENT -> TOP DRUGS) */}
            {activeStudy.study_type === 'event_exploration' && (() => {
              const p = activeStudy.payload;
              const t = p.totals || {};
              const recentYears = (p.annual_trend || []).slice(-5);
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {(inView) => (
                      <>
                        <span className="pill-badge pill-cyan">Event Pulse</span>
                        <div className="kicker">Adverse Event Overview</div>
                        <h1 className="display-title">{activeStudy.event_pt}</h1>
                        <GiantNumber value={t.total_reports ?? 0} active={inView} />
                        <p className="lead-line">
                          spontaneous FDA reports · {t.serious_pct ?? 0}% marked serious ·{' '}
                          {Number(t.fatal_reports || 0).toLocaleString()} fatal outcomes reported
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Most Frequently Co-Reported</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Top 5 Medications</h2>
                        <ScrollBars
                          items={p.top_drugs || []}
                          labelKey="term"
                          active={inView}
                          maxItems={5}
                          onPick={(drugName) => runQuery('disprop', drugName, activeStudy.event_pt || '')}
                        />
                        <p className="lead-line" style={{ fontSize: 13 }}>
                          Tap any medication bar to inspect its dedicated reporting ratio and FDA label.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(3)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Global Footprint</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Top Countries</h2>
                        <ScrollBars items={p.top_countries || []} labelKey="term" active={inView} maxItems={5} />
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-3" index={3} activeChapter={activeChapter}>
                    {(inView) => (
                      <>
                        <div className="kicker">Recent Reporting Trend</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Last 5 Years</h2>
                        <ScrollBars items={recentYears} labelKey="year" active={inView} maxItems={5} />
                        <div style={{ display: 'flex', gap: 10, marginTop: 6, flexWrap: 'wrap', justifyContent: 'center' }}>
                          <a className="hud-btn hud-btn-primary" href={`/api/studies/${activeStudy.id}/export?fmt=html`}>
                            Save Snapshot (.html)
                          </a>
                        </div>
                        <PublicDisclaimerFooter />
                      </>
                    )}
                  </ScrollScreen>
                </>
              );
            })()}

            {/* 4C) EMERGING AE RADAR STORY (WITH 100% VERIFIABLE OPENFDA PROVENANCE) */}
            {activeStudy.study_type === 'emerging_signals' && (() => {
              const p = activeStudy.payload;
              const t = p.totals || {};
              const prov = p.provenance || {};
              const wins = prov.windows || {};
              const rw = wins.recent || {};
              const pw = wins.prior || {};
              const lbl = prov.label_source;
              const urls = prov.verifiable_urls || {};
              const surging: any[] = (p.surging_events || []).slice(0, 5);
              const unmatched: any[] = (p.unmatched_events || []).slice(0, 5);
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {(inView) => (
                      <>
                        <span className="pill-badge pill-cyan">Emerging AE Radar</span>
                        <div className="kicker">
                          {rw.from}..{rw.to} vs. {pw.from}..{pw.to}
                        </div>
                        <h1 className="display-title">{activeStudy.drug}</h1>
                        <div className="trio-grid">
                          <div className="trio-card">
                            <div className="trio-num"><CountNum value={t.newly_emerging_count ?? 0} active={inView} /></div>
                            <div className="trio-lbl">Newly Emerging</div>
                          </div>
                          <div className="trio-card">
                            <div className="trio-num"><CountNum value={t.surging_count ?? 0} active={inView} /></div>
                            <div className="trio-lbl">Surging Share (≥1.5x)</div>
                          </div>
                          <div className="trio-card">
                            <div className="trio-num"><CountNum value={t.unmatched_label_count ?? 0} active={inView} /></div>
                            <div className="trio-lbl">Unmatched in Label</div>
                          </div>
                        </div>
                        <p className="lead-line">
                          Comparing {Number(t.recent_drug_reports || 0).toLocaleString()} recent reports against{' '}
                          {Number(t.prior_drug_reports || 0).toLocaleString()} prior baseline reports.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Growing Faster Than Baseline</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>
                          Surging Reporting Share
                        </h2>
                        {surging.length > 0 ? (
                          <div className="bars-stage">
                            {surging.map((row: any, i: number) => {
                              const maxC = Math.max(1, ...surging.map((x: any) => Number(x.recent_count || 0)));
                              const pct = Math.max(6, Math.round((Number(row.recent_count || 0) / maxC) * 100));
                              return (
                                <div
                                  key={`${row.event_pt}-${i}`}
                                  className="bar-row clickable"
                                  onClick={() => runQuery('disprop', activeStudy.drug || '', row.event_pt)}
                                >
                                  <div className="bar-head">
                                    <span>{row.event_pt}</span>
                                    <span style={{ color: 'var(--indigo)', fontVariantNumeric: 'tabular-nums' }}>
                                      {Number(row.recent_count).toLocaleString()} ·{' '}
                                      {row.share_ratio != null ? `${row.share_ratio}x share` : 'New in Top 100'}
                                    </span>
                                  </div>
                                  <div className="bar-track">
                                    <div className="bar-fill" style={{ width: inView ? `${pct}%` : '0%' }} />
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        ) : (
                          <p className="lead-line">No events surged ≥1.5x in reporting share during this window.</p>
                        )}
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(3)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Not Directly Matched in Label Text</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>
                          Unmatched & Check Wording
                        </h2>
                        {unmatched.length > 0 ? (
                          <div className="bars-stage">
                            {unmatched.map((row: any, i: number) => {
                              const maxC = Math.max(1, ...unmatched.map((x: any) => Number(x.recent_count || 0)));
                              const pct = Math.max(6, Math.round((Number(row.recent_count || 0) / maxC) * 100));
                              return (
                                <div
                                  key={`${row.event_pt}-${i}`}
                                  className="bar-row clickable"
                                  onClick={() => runQuery('disprop', activeStudy.drug || '', row.event_pt)}
                                >
                                  <div className="bar-head">
                                    <span>{row.event_pt}</span>
                                    <span style={{ color: 'var(--rose)', fontVariantNumeric: 'tabular-nums' }}>
                                      {Number(row.recent_count).toLocaleString()} · ROR {row.recent_ror ?? '—'}x
                                    </span>
                                  </div>
                                  <div className="bar-track">
                                    <div className="bar-fill" style={{ width: inView ? `${pct}%` : '0%' }} />
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        ) : (
                          <p className="lead-line">All top recent patterns were directly matched in the FDA label text.</p>
                        )}
                        <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: 0 }}>
                          Some terms may use different wording than the FDA label (e.g. “impaired” vs “delayed”). Check AI synthesis for verbatim label quotes.
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-3" index={3} activeChapter={activeChapter}>
                    {() => (
                      <>
                        <div className="kicker">100% Verifiable Data Provenance</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(26px, 4.2vw, 40px)' }}>
                          Audit Raw FDA Sources
                        </h2>
                        <div className="quote-glass">
                          <div>
                            <strong>FDA SPL Label Reference:</strong>{' '}
                            {lbl
                              ? `${lbl.brand_name || lbl.generic_name || activeStudy.drug} · set_id: ${lbl.set_id || 'N/A'} · effective: ${lbl.effective_time || 'N/A'}`
                              : 'Unavailable'}
                          </div>
                          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}>
                            {urls.recent_top_events && (
                              <a className="chip-btn" href={urls.recent_top_events} target="_blank" rel="noreferrer">
                                Verify Recent FAERS JSON ↗
                              </a>
                            )}
                            {urls.prior_top_events && (
                              <a className="chip-btn" href={urls.prior_top_events} target="_blank" rel="noreferrer">
                                Verify Prior Baseline JSON ↗
                              </a>
                            )}
                            {urls.fda_label_spl && (
                              <a className="chip-btn" href={urls.fda_label_spl} target="_blank" rel="noreferrer">
                                Verify FDA SPL Label JSON ↗
                              </a>
                            )}
                          </div>
                        </div>
                        <a className="hud-btn hud-btn-primary" href={`/api/studies/${activeStudy.id}/export?fmt=html`}>
                          Save Verifiable Snapshot (.html)
                        </a>
                        <PublicDisclaimerFooter />
                      </>
                    )}
                  </ScrollScreen>
                </>
              );
            })()}

            {/* 5) COHORT & ONSET TIMING STORY */}
            {activeStudy.study_type === 'cohort_analysis' && (() => {
              const p = activeStudy.payload;
              const tto = p.time_to_onset || {};
              const dd = p.deduplication || {};
              return (
                <>
                  <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(1)}>
                    {(inView) => (
                      <>
                        <span className="pill-badge pill-cyan">Reported Onset Timing</span>
                        <div className="kicker">{activeStudy.drug} → {activeStudy.event_pt || 'All Events'}</div>
                        <GiantNumber value={tto.median_days} suffix="d" active={inView} />
                        <p className="lead-line">
                          median reported days to onset (IQR {tto.q1_days ?? '—'}–{tto.q3_days ?? '—'}d across {tto.valid_n || 0} dated reports)
                        </p>
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-1" index={1} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(2)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Timing Curve</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Reported Onset Windows</h2>
                        <ScrollBars items={tto.bins || []} labelKey="bucket" active={inView} maxItems={6} />
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-2" index={2} activeChapter={activeChapter} showNextCue onNext={() => jumpTo(3)}>
                    {(inView) => (
                      <>
                        <div className="kicker">Structured Action Field</div>
                        <h2 className="display-title" style={{ fontSize: 'clamp(28px, 4.5vw, 44px)' }}>Action Taken With Drug</h2>
                        <ScrollBars items={p.dechallenge_action || []} labelKey="label" active={inView} maxItems={4} />
                      </>
                    )}
                  </ScrollScreen>

                  <ScrollScreen id="chapter-3" index={3} activeChapter={activeChapter}>
                    {(inView) => {
                      const demo = p.demographics || {};
                      const sexList: any[] = demo.sex || [];
                      const knownSex = sexList.filter((s) => s.label === 'Female' || s.label === 'Male');
                      const knownTotal = knownSex.reduce((acc, s) => acc + Number(s.count || 0), 0);
                      const topSex = knownSex[0];
                      const topSexPct = topSex && knownTotal > 0 ? Math.round((Number(topSex.count) / knownTotal) * 100) : null;
                      const comeds: any[] = (p.top_comedications || []).slice(0, 5);
                      return (
                        <>
                          <div className="kicker">Patient Profile &amp; Co-Medications</div>
                          <div className="trio-grid">
                            <div className="trio-card">
                              <div className="trio-num">
                                {demo.median_age_years != null ? (
                                  <>
                                    <CountNum value={demo.median_age_years} active={inView} />y
                                  </>
                                ) : (
                                  'N/A'
                                )}
                              </div>
                              <div className="trio-lbl">Median Age</div>
                            </div>
                            <div className="trio-card">
                              <div className="trio-num">
                                {topSexPct != null ? (
                                  <>
                                    <CountNum value={topSexPct} active={inView} />%
                                  </>
                                ) : (
                                  'N/A'
                                )}
                              </div>
                              <div className="trio-lbl">{topSex ? `${topSex.label} (of known sex)` : 'Sex Reported'}</div>
                            </div>
                            <div className="trio-card">
                              <div className="trio-num">
                                <CountNum value={dd.unique_cases_analyzed || 0} active={inView} />
                              </div>
                              <div className="trio-lbl">
                                Sampled (of {Number(dd.total_matching_openfda || 0).toLocaleString()})
                              </div>
                            </div>
                          </div>
                          {comeds.length > 0 && (
                            <div style={{ maxWidth: 640 }}>
                              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', fontWeight: 700, marginBottom: 8 }}>
                                Commonly Co-Reported Medications
                              </div>
                              <div className="preset-grid" style={{ justifyContent: 'center' }}>
                                {comeds.map((m: any) => (
                                  <span key={m.name} className="chip-btn" style={{ cursor: 'default' }}>
                                    {m.name} <strong style={{ color: 'var(--indigo)', marginLeft: 4 }}>{m.count}</strong>
                                  </span>
                                ))}
                              </div>
                            </div>
                          )}
                          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center', marginTop: 4 }}>
                            <a className="hud-btn hud-btn-primary" href={`/api/studies/${activeStudy.id}/export?fmt=html`}>
                              Save Snapshot (.html)
                            </a>
                            <a className="hud-btn" href={`/api/studies/${activeStudy.id}/export?fmt=csv`}>
                              Download CSV
                            </a>
                          </div>
                          <PublicDisclaimerFooter />
                        </>
                      );
                    }}
                  </ScrollScreen>
                </>
              );
            })()}

            {/* 6) MINIMALIST CUSTOM QUERY VIEW (Query Logic + API URL + Top 5 Preview + Download All) */}
            {activeStudy.study_type === 'custom_query' && (() => {
              const p = activeStudy.payload || {};
              const totals = p.totals || {};
              const pills: Array<{ label: string; value: string }> = p.filter_pills || [];
              const cols: Array<{ key: string; label: string }> = p.columns || [];
              const preview: Array<Record<string, any>> = (p.preview_items || []).slice(0, 5);
              const apiUrl: string = p.api_url || '';
              return (
                <ScrollScreen id="chapter-0" index={0} activeChapter={activeChapter}>
                  {() => (
                    <div className="cq-wrap">
                      <span className="pill-badge pill-cyan">Confirmed openFDA Query</span>
                      <h1 className="display-title" style={{ fontSize: 'clamp(24px, 3.6vw, 36px)', marginTop: 4 }}>
                        {activeStudy.title}
                      </h1>

                      {/* 1. Query Logic: Plain Explanation + Exact API URL */}
                      <div className="cq-card">
                        <div className="cq-section-label">Query Logic</div>
                        <p className="cq-plain">{p.plain_explanation || 'Custom openFDA FAERS query.'}</p>
                        {pills.length > 0 && (
                          <div className="cq-pills">
                            {pills.map((pill, idx) => (
                              <span key={idx} className="cq-pill">
                                <strong>{pill.label}:</strong> {pill.value}
                              </span>
                            ))}
                          </div>
                        )}
                        {apiUrl && (
                          <div className="cq-url-row">
                            <code className="cq-url-code">{apiUrl}</code>
                            <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
                              <button
                                type="button"
                                className="chip-btn"
                                onClick={() => {
                                  navigator.clipboard?.writeText(apiUrl).catch(() => {});
                                }}
                              >
                                Copy URL
                              </button>
                              <a className="chip-btn" href={apiUrl} target="_blank" rel="noreferrer">
                                Open JSON ↗
                              </a>
                            </div>
                          </div>
                        )}
                      </div>

                      {/* 2. Result Preview (strictly <= 5 items) */}
                      <div className="cq-card">
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
                          <div className="cq-section-label">Result Preview (Max 5 Items)</div>
                          <div style={{ fontSize: 12, color: 'var(--text-muted)', fontVariantNumeric: 'tabular-nums' }}>
                            Previewing {preview.length} of{' '}
                            <strong>{Number(totals.total_matching_reports || 0).toLocaleString()}</strong> total in FAERS
                          </div>
                        </div>
                        {preview.length > 0 && cols.length > 0 ? (
                          <div className="cq-table-wrap">
                            <table className="cq-table">
                              <thead>
                                <tr>
                                  {cols.map((c) => (
                                    <th key={c.key}>{c.label}</th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody>
                                {preview.map((row, rIdx) => (
                                  <tr key={rIdx}>
                                    {cols.map((c) => (
                                      <td key={c.key}>{row[c.key] ?? '—'}</td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        ) : (
                          <div style={{ fontSize: 13, color: 'var(--text-muted)', padding: '8px 0' }}>
                            No matching records returned for this query.
                          </div>
                        )}
                      </div>

                      {/* 3. Full Untruncated Streaming Download */}
                      {(() => {
                        const isCases = p.mode === 'cases';
                        const totalCount = isCases
                          ? Number(totals.total_matching_reports || 0)
                          : Number(totals.fetched_items || 0);
                        const isLarge = isCases && totalCount > 5000;
                        const estPages = Math.max(1, Math.ceil(totalCount / 1000));
                        const csvHref = `/api/studies/${activeStudy.id}/export?fmt=csv`;
                        const jsonHref = `/api/studies/${activeStudy.id}/export?fmt=json`;
                        return (
                          <div style={{ width: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
                            {pendingLargeDownload && isLarge && (
                              <div className="cq-card" style={{ borderColor: 'rgba(217, 119, 6, 0.35)', background: 'rgba(255, 251, 235, 0.94)' }}>
                                {apiKeyStatus.cloudMode ? (
                                  <>
                                    <div style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.55 }}>
                                      <strong>Cloud Demo Export Limit (5,000 rows):</strong>{' '}
                                      This query matches <strong>{totalCount.toLocaleString()}</strong> FAERS records.
                                      The online demo streams up to <strong>5,000 rows</strong> to keep the shared server fast.
                                      Download the local desktop app for unlimited full streaming.
                                    </div>
                                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                                      <a
                                        className="hud-btn hud-btn-primary"
                                        href={pendingLargeDownload === 'csv' ? csvHref : jsonHref}
                                        onClick={() => {
                                          setDownloadNotice(
                                            `Streaming ${pendingLargeDownload.toUpperCase()} directly from openFDA — keep this tab open until your browser finishes saving the file.`,
                                          );
                                          setPendingLargeDownload(null);
                                        }}
                                      >
                                        Download First 5,000 Rows ({pendingLargeDownload.toUpperCase()})
                                      </a>
                                      <a
                                        className="hud-btn"
                                        href="https://github.com/seldas/PVS-Open/releases/latest"
                                        target="_blank"
                                        rel="noreferrer"
                                      >
                                        Get Local App (Unlimited) ↗
                                      </a>
                                      <button type="button" className="hud-btn" onClick={() => setPendingLargeDownload(null)}>
                                        Cancel
                                      </button>
                                    </div>
                                  </>
                                ) : !apiKeyStatus.hasKey ? (
                                  <>
                                    <div style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.55 }}>
                                      <strong>Recommended before downloading {totalCount.toLocaleString()} rows (~{estPages.toLocaleString()} pages):</strong>{' '}
                                      No openFDA API key is set (default limit: <strong>40 req/min</strong>).
                                      Adding a free key takes ~30 seconds and boosts speed 6x (240 req/min, 120k/day):
                                    </div>
                                    <ol style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: 'var(--text-dim)', lineHeight: 1.55 }}>
                                      <li>
                                        Request a free key at{' '}
                                        <a href="https://open.fda.gov/apis/authentication/" target="_blank" rel="noreferrer" style={{ color: 'var(--indigo)', fontWeight: 600 }}>
                                          open.fda.gov/apis/authentication ↗
                                        </a>
                                      </li>
                                      <li>Paste it into <strong>Settings &amp; Library → openFDA API Key</strong>.</li>
                                    </ol>
                                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 2 }}>
                                      <button
                                        type="button"
                                        className="hud-btn hud-btn-primary"
                                        onClick={() => {
                                          setPendingLargeDownload(null);
                                          setModalOpen(true);
                                        }}
                                      >
                                        Add Free API Key
                                      </button>
                                      <a
                                        className="hud-btn"
                                        href={pendingLargeDownload === 'csv' ? csvHref : jsonHref}
                                        onClick={() => {
                                          setDownloadNotice(
                                            `Streaming ${pendingLargeDownload.toUpperCase()} in smooth paced mode — large exports may take 1–2 minutes. Keep this tab open until your browser finishes saving.`,
                                          );
                                          setPendingLargeDownload(null);
                                        }}
                                      >
                                        Proceed Without Key (Smooth Paced Mode)
                                      </a>
                                      <button type="button" className="hud-btn" onClick={() => setPendingLargeDownload(null)}>
                                        Cancel
                                      </button>
                                    </div>
                                  </>
                                ) : (
                                  <>
                                    <div style={{ fontSize: 13, color: 'var(--text)', lineHeight: 1.5 }}>
                                      <strong>Confirm full streaming download ({pendingLargeDownload.toUpperCase()}):</strong>{' '}
                                      This will stream all <strong>{totalCount.toLocaleString()}</strong> matching FAERS records
                                      (~{estPages.toLocaleString()} openFDA API pages, using automatic date sharding if &gt;25,000).
                                    </div>
                                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                                      <a
                                        className="hud-btn hud-btn-primary"
                                        href={pendingLargeDownload === 'csv' ? csvHref : jsonHref}
                                        onClick={() => {
                                          setDownloadNotice(
                                            `Streaming all ${totalCount.toLocaleString()} rows (${pendingLargeDownload.toUpperCase()}) directly from openFDA — keep this tab open until your browser finishes saving.`,
                                          );
                                          setPendingLargeDownload(null);
                                        }}
                                      >
                                        Confirm &amp; Download All {totalCount.toLocaleString()} Rows
                                      </a>
                                      <button type="button" className="hud-btn" onClick={() => setPendingLargeDownload(null)}>
                                        Cancel
                                      </button>
                                    </div>
                                  </>
                                )}
                              </div>
                            )}

                            {downloadNotice && (
                              <div style={{ fontSize: 12.5, color: 'var(--indigo)', fontWeight: 500, textAlign: 'center', maxWidth: 640 }}>
                                {downloadNotice}
                              </div>
                            )}

                            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center', marginTop: 4 }}>
                              {isLarge ? (
                                <>
                                  <button
                                    type="button"
                                    className="hud-btn hud-btn-primary"
                                    onClick={() => setPendingLargeDownload('csv')}
                                  >
                                    Download All {totalCount.toLocaleString()} Rows (CSV)
                                  </button>
                                  <button
                                    type="button"
                                    className="hud-btn"
                                    onClick={() => setPendingLargeDownload('json')}
                                  >
                                    Download All {totalCount.toLocaleString()} Rows (JSON)
                                  </button>
                                </>
                              ) : (
                                <>
                                  <a className="hud-btn hud-btn-primary" href={csvHref}>
                                    Download All {totalCount.toLocaleString()} Rows (CSV)
                                  </a>
                                  <a className="hud-btn" href={jsonHref}>
                                    Download All {totalCount.toLocaleString()} Rows (JSON)
                                  </a>
                                </>
                              )}
                              <a className="hud-btn" href={`/api/studies/${activeStudy.id}/export?fmt=html`}>
                                Save Snapshot (.html)
                              </a>
                            </div>
                          </div>
                        );
                      })()}
                      <PublicDisclaimerFooter />
                    </div>
                  )}
                </ScrollScreen>
              );
            })()}
          </>
        )}
      </div>

      {/* Floating Settings, openFDA API Key, MCP Connect & Saved Studies Modal */}
      {modalOpen && (
        <div className="modal-backdrop" onClick={() => setModalOpen(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <strong style={{ fontSize: 16 }}>Settings & Library</strong>
              <button type="button" className="hud-btn" style={{ padding: '4px 10px' }} onClick={() => setModalOpen(false)}>
                ✕
              </button>
            </div>

            {/* 1. Optional openFDA API Key (Local Mode) OR Cloud Endpoints (Cloud Mode) */}
            {apiKeyStatus.cloudMode ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <span style={{ fontSize: 11.5, color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
                  Cloud AI Endpoints
                </span>
                <div style={{ fontSize: 12.5, color: 'var(--text-dim)' }}>
                  <strong>Remote MCP:</strong> <code>{apiKeyStatus.mcpEndpoint}</code>
                </div>
                <div style={{ fontSize: 12.5, color: 'var(--text-dim)' }}>
                  <strong>OpenAPI (ChatGPT GPTs):</strong> <code>{apiKeyStatus.openapiUrl}</code>
                </div>
              </div>
            ) : (
              <>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: 11.5, color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
                      openFDA API Key (Optional)
                    </span>
                    <span className={`pill-badge ${apiKeyStatus.hasKey ? 'pill-emerald' : 'pill-cyan'}`} style={{ padding: '3px 9px', fontSize: 11 }}>
                      {apiKeyStatus.hasKey ? `✓ Saved (${apiKeyStatus.masked})` : 'Default Quota (1k/day)'}
                    </span>
                  </div>
                  <form onSubmit={handleSaveApiKey} style={{ display: 'flex', gap: 8 }}>
                    <input
                      type="password"
                      className="modal-input"
                      value={apiKeyInput}
                      onChange={(e) => setApiKeyInput(e.target.value)}
                      placeholder="Paste free openFDA API key (raises quota to 120k/day)..."
                    />
                    <button type="submit" className="hud-btn hud-btn-primary" style={{ whiteSpace: 'nowrap' }} disabled={apiKeySaving}>
                      {apiKeySaving ? 'Checking…' : 'Save'}
                    </button>
                    {apiKeyStatus.hasKey && (
                      <button type="button" className="hud-btn" onClick={handleClearApiKey} disabled={apiKeySaving}>
                        Clear
                      </button>
                    )}
                  </form>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                    Get a free key at{' '}
                    <a
                      href="https://open.fda.gov/apis/authentication/"
                      target="_blank"
                      rel="noreferrer"
                      style={{ color: 'var(--indigo)', fontWeight: 600 }}
                    >
                      open.fda.gov/apis/authentication
                    </a>
                    . Stored locally and shared with your AI MCP tools automatically.
                  </div>
                  {apiKeyToast && (
                    <div style={{ fontSize: 12, color: apiKeyError ? '#e11d48' : 'var(--indigo)', fontWeight: 500 }}>
                      {apiKeyToast}
                    </div>
                  )}
                </div>

                {/* 2. 1-Click MCP Connection */}
                <div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: 11.5, color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
                      Connect Desktop AI Companion (1-Click MCP)
                    </span>
                    {mcpConfigJson && (
                      <button
                        type="button"
                        className="hud-btn"
                        style={{ padding: '4px 10px', fontSize: 11.5 }}
                        onClick={handleCopyMcpConfig}
                      >
                        {copiedMcpConfig ? '✓ Copied JSON' : 'Copy MCP JSON'}
                      </button>
                    )}
                  </div>
                  <div className="preset-grid">
                    {mcpClients.map((c) => {
                      const isDrift = Boolean(c.registered && c.path_mismatch);
                      return (
                        <button
                          key={c.client}
                          type="button"
                          className="chip-btn"
                          style={
                            isDrift
                              ? { borderColor: '#f59e0b', color: '#b45309', background: '#fffbeb' }
                              : c.registered
                                ? { borderColor: '#10b981', color: '#059669', background: '#ecfdf5' }
                                : undefined
                          }
                          title={
                            isDrift
                              ? `Registered path differs from current app (${c.registered_command}). Click to reconnect.`
                              : c.config_path
                          }
                          onClick={() => handleRegisterMcp(c.client)}
                        >
                          {isDrift ? '⚠ ' : c.registered ? '✓ ' : '+ '}
                          {clientDisplayName(c.client)}
                          {isDrift ? ' (Reconnect)' : ''}
                        </button>
                      );
                    })}
                  </div>
                  {mcpToast && (
                    <div style={{ fontSize: 12, color: 'var(--indigo)', marginTop: 6 }}>{mcpToast}</div>
                  )}
                </div>
              </>
            )}

            {/* 3. Saved Studies History (Local Mode Only — Cloud Demo is stateless) */}
            {!apiKeyStatus.cloudMode && (() => {
              const q = libraryQuery.trim().toLowerCase();
              const filteredStudies = q
                ? studies.filter(
                    (st) =>
                      st.title.toLowerCase().includes(q) ||
                      (st.drug && st.drug.toLowerCase().includes(q)) ||
                      (st.event_pt && st.event_pt.toLowerCase().includes(q)),
                  )
                : studies;
              return (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <span style={{ fontSize: 11.5, color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
                      Saved Studies ({filteredStudies.length}{q ? ` / ${studies.length}` : ''})
                    </span>
                  </div>
                  {studies.length > 0 && (
                    <input
                      type="search"
                      className="modal-input"
                      value={libraryQuery}
                      onChange={(e) => setLibraryQuery(e.target.value)}
                      placeholder="Filter saved studies by drug, event, or title…"
                    />
                  )}
                  {filteredStudies.length > 0 ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 230, overflowY: 'auto' }}>
                      {filteredStudies.map((st) => (
                        <div
                          key={st.id}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                            padding: '7px 10px',
                            borderRadius: 10,
                            border: '1px solid rgba(15, 23, 42, 0.08)',
                            background: activeStudy?.id === st.id ? 'rgba(99, 102, 241, 0.07)' : 'rgba(255,255,255,0.7)',
                          }}
                        >
                          <button
                            type="button"
                            onClick={() => openStudy(st.id)}
                            style={{
                              flex: 1,
                              minWidth: 0,
                              textAlign: 'left',
                              background: 'none',
                              border: 'none',
                              padding: 0,
                              cursor: 'pointer',
                              display: 'flex',
                              flexDirection: 'column',
                              gap: 2,
                            }}
                          >
                            <span
                              style={{
                                fontSize: 13,
                                fontWeight: 600,
                                color: 'var(--text)',
                                whiteSpace: 'nowrap',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                              }}
                            >
                              {st.title}
                            </span>
                            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                              {studyTypeLabel(st.study_type)} · {(st.created_at || '').slice(0, 10)}
                            </span>
                          </button>
                          <button
                            type="button"
                            aria-label={`Delete ${st.title}`}
                            title="Delete study"
                            onClick={() => handleDeleteStudy(st.id)}
                            style={{
                              background: 'none',
                              border: 'none',
                              color: 'var(--text-muted)',
                              cursor: 'pointer',
                              fontSize: 14,
                              padding: '2px 6px',
                              borderRadius: 6,
                              lineHeight: 1,
                            }}
                          >
                            ✕
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : studies.length > 0 ? (
                    <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                      No saved studies match &ldquo;{libraryQuery.trim()}&rdquo;.
                    </div>
                  ) : (
                    <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                      No saved studies yet. Ask your AI assistant about any drug to create your first visual story.
                    </div>
                  )}
                </div>
              );
            })()}

            {/* 4. Local Storage & Server Controls (Local Mode Only) */}
            {!apiKeyStatus.cloudMode && (
              <div
                style={{
                  borderTop: '1px solid rgba(15, 23, 42, 0.08)',
                  paddingTop: 12,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 8,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 11.5, color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700 }}>
                    Local Storage &amp; Server
                  </span>
                  <span style={{ fontSize: 12, color: 'var(--text-dim)' }}>
                    {formatBytes(health?.workspace?.db_size_bytes)} · {(health?.workspace?.cached_queries ?? 0).toLocaleString()} cached
                  </span>
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <button type="button" className="hud-btn" onClick={handleClearCache} disabled={serverStopped}>
                    Clear Cache
                  </button>
                  {!confirmShutdown ? (
                    <button
                      type="button"
                      className="hud-btn"
                      onClick={() => setConfirmShutdown(true)}
                      disabled={serverStopped}
                    >
                      {serverStopped ? 'Server Stopped' : 'Stop Local Server'}
                    </button>
                  ) : (
                    <>
                      <button
                        type="button"
                        className="hud-btn"
                        style={{ borderColor: '#f43f5e', color: '#e11d48' }}
                        onClick={handleShutdownServer}
                      >
                        Confirm Stop
                      </button>
                      <button type="button" className="hud-btn" onClick={() => setConfirmShutdown(false)}>
                        Cancel
                      </button>
                    </>
                  )}
                </div>
                {maintenanceToast && (
                  <div style={{ fontSize: 12, color: 'var(--indigo)', fontWeight: 500 }}>{maintenanceToast}</div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
