export type IssueSeverity = 'Critical' | 'High' | 'Medium' | 'Low' | 'Info';
export type AnalysisSource = 'static' | 'ai_demo' | 'ai_live';
export type FixStatus = 'pending' | 'approved' | 'rejected' | 'applied';
export type ConfidenceLevel = 'High' | 'Medium' | 'Low';

export const ISSUE_SEVERITIES: readonly IssueSeverity[] = [
  'Critical',
  'High',
  'Medium',
  'Low',
  'Info',
] as const;

export interface DebugFinding {
  id: string;
  scan_id: string;
  workspace_id: string;
  file_path: string;
  line_start: number | null;
  line_end: number | null;
  severity: IssueSeverity;
  source: AnalysisSource;
  title: string;
  explanation: string;
  suggested_correction: string;
  confidence: ConfidenceLevel;
  fix_status: FixStatus;
  original_code: string | null;
  proposed_code: string | null;
  diff_text: string | null;
}

export interface DebugScan {
  id: string;
  owner_id: string;
  workspace_id: string;
  provider_mode: string;
  provider_label: string;
  is_demo: boolean;
  scanned_files: string[];
  skipped_files: string[];
  findings: DebugFinding[];
  created_at: string;
}
