export interface GeneratedFileItem {
  path: string;
  content: string;
  language: string;
}

export interface CodeGenRequest {
  plan_id: string;
  target_scope: string;
  tech_stack: string[];
}

export interface CodeGenSession {
  id: string;
  owner_id: string;
  plan_id: string;
  target_scope: string;
  tech_stack: string[];
  provider_mode: string;
  provider_label: string;
  is_demo: boolean;
  is_approved: boolean;
  files: GeneratedFileItem[];
  created_at: string;
  updated_at: string;
}
