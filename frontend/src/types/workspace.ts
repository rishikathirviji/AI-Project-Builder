export interface Workspace {
  id: string;
  owner_id: string;
  session_id: string;
  name: string;
  file_count: number;
  total_bytes: number;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceEntry {
  path: string;
  name: string;
  kind: 'file' | 'folder';
  size_bytes: number;
  modified_at: string;
}

export interface WorkspaceFile {
  path: string;
  content: string;
  size_bytes: number;
  modified_at: string;
}

export interface FileVersion {
  id: string;
  workspace_id: string;
  file_path: string;
  size_bytes: number;
  created_at: string;
}
