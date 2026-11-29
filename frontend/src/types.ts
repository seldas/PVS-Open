export interface StudyMeta {
  id: string;
  study_type:
    | 'drug_exploration'
    | 'event_exploration'
    | 'disproportionality'
    | 'signal_screening'
    | 'cohort_analysis'
    | 'temporal_diff'
    | 'drug_comparison'
    | 'emerging_signals'
    | 'custom_query';
  title: string;
  drug: string | null;
  event_pt: string | null;
  filters: Record<string, unknown>;
  summary: Record<string, unknown>;
  parent_study_id?: string | null;
  created_at: string;
}

export interface StudyDetail extends StudyMeta {
  payload: Record<string, any>;
}

export interface HealthInfo {
  status: string;
  version: string;
  has_openfda_api_key: boolean;
  public_data_notice: string;
  workspace: {
    db_path: string;
    db_size_bytes?: number;
    total_studies: number;
    cached_queries: number;
  };
}

export interface McpClientStatus {
  client: string;
  config_path: string;
  registered: boolean;
  registered_command?: string | null;
  expected_command?: string;
  path_mismatch?: boolean;
}
