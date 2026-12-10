export type ProjectComplexity = 'Beginner' | 'Intermediate' | 'Advanced';

export const PROJECT_COMPLEXITIES: readonly ProjectComplexity[] = [
  'Beginner',
  'Intermediate',
  'Advanced',
] as const;

export interface PlanMilestone {
  title: string;
  description: string;
  tasks: string[];
}

export interface PlanTaskItem {
  id: string;
  title: string;
  milestone: string;
  completed: boolean;
}

export interface PlanSections {
  project_overview: string;
  problem_statement: string;
  proposed_solution: string;
  target_users: string[];
  core_features: string[];
  optional_features: string[];
  recommended_tech_stack: string[];
  frontend_architecture: string;
  backend_architecture: string;
  database_design: string;
  api_endpoint_suggestions: string[];
  folder_structure: string;
  development_milestones: PlanMilestone[];
  task_checklist: PlanTaskItem[];
  testing_strategy: string;
  deployment_suggestions: string;
  potential_challenges: string[];
}

export interface PlanGenerateRequest {
  project_id?: string | null;
  idea: string;
  description: string;
  complexity: ProjectComplexity;
}

export interface PlanGenerateResponse {
  provider_mode: string;
  provider_label: string;
  is_demo: boolean;
  idea: string;
  description: string;
  complexity: ProjectComplexity;
  plan: PlanSections;
}

export interface PlanSaveRequest {
  project_id?: string | null;
  idea: string;
  description: string;
  complexity: ProjectComplexity;
  provider_mode: string;
  is_demo: boolean;
  plan: PlanSections;
}

export interface SavedPlan {
  id: string;
  owner_id: string;
  project_id: string | null;
  idea: string;
  description: string;
  complexity: ProjectComplexity;
  provider_mode: string;
  is_demo: boolean;
  plan: PlanSections;
  created_at: string;
  updated_at: string;
}
