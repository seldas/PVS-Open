import { HealthInfo, McpClientStatus, StudyDetail, StudyMeta } from './types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    let message = text || `HTTP ${res.status}`;
    try {
      const parsed = JSON.parse(text);
      if (parsed && typeof parsed.detail === 'string') {
        message = parsed.detail;
      }
    } catch {
      // keep raw text
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthInfo>('/api/health'),
  listStudies: () => request<{ studies: StudyMeta[] }>('/api/studies?limit=100'),
  getStudy: (id: string) => request<StudyDetail>(`/api/studies/${encodeURIComponent(id)}`),
  deleteStudy: (id: string) =>
    request<{ deleted: boolean }>(`/api/studies/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  rerunDiff: (id: string) =>
    request<StudyDetail>(`/api/studies/${encodeURIComponent(id)}/rerun-diff`, { method: 'POST' }),

  mcpStatus: () =>
    request<{ clients: McpClientStatus[]; frozen: boolean; config_json?: string | null }>('/api/mcp/status'),
  registerMcp: (client: string) =>
    request<{ client: string; config_path: string; registered: boolean }>(
      `/api/mcp/register?client=${encodeURIComponent(client)}`,
      { method: 'POST' },
    ),
  getSettings: () =>
    request<{
      cloud_mode: boolean;
      mcp_endpoint: string;
      openapi_url: string;
      chatgpt_gpt_url: string | null;
      has_openfda_api_key: boolean;
      masked_key: string | null;
      data_dir: string | null;
    }>('/api/settings'),
  saveApiKey: (apiKey: string | null) =>
    request<{
      has_openfda_api_key: boolean;
      masked_key: string | null;
      verified?: boolean | null;
      message?: string | null;
    }>('/api/settings/api-key', {
      method: 'POST',
      body: JSON.stringify({ api_key: apiKey }),
    }),
  clearCache: () =>
    request<{ cleared_entries: number; db_size_bytes: number }>('/api/cache/clear', {
      method: 'POST',
    }),
  shutdownServer: () =>
    request<{ shutting_down: boolean }>('/api/shutdown', {
      method: 'POST',
    }),

  exploreDrug: (body: Record<string, unknown>) =>
    request<StudyDetail>('/api/explore/drug', { method: 'POST', body: JSON.stringify(body) }),

  disproportionality: (body: Record<string, unknown>) =>
    request<StudyDetail>('/api/disproportionality', { method: 'POST', body: JSON.stringify(body) }),

  screenSignals: (body: Record<string, unknown>) =>
    request<StudyDetail>('/api/screen-signals', { method: 'POST', body: JSON.stringify(body) }),

  cohort: (body: Record<string, unknown>) =>
    request<StudyDetail>('/api/cohort', { method: 'POST', body: JSON.stringify(body) }),

  compareDrugs: (body: Record<string, unknown>) =>
    request<StudyDetail>('/api/compare-drugs', { method: 'POST', body: JSON.stringify(body) }),
};
