import { HealthInfo, McpClientStatus, StudyDetail, StudyMeta } from './types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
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

  mcpStatus: () => request<{ clients: McpClientStatus[]; frozen: boolean }>('/api/mcp/status'),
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
    request<{ has_openfda_api_key: boolean; masked_key: string | null }>('/api/settings/api-key', {
      method: 'POST',
      body: JSON.stringify({ api_key: apiKey }),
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
