export interface FileRecord {
  id: number | null;
  original_path: string;
  current_path: string;
  original_name: string;
  current_name: string;
  extension: string;
  file_type: string;
  file_size: number;
  modified_date: string;
  sha256_hash: string;
  category: string;
  description: string;
  keywords: string;
  confidence: number;
  analyzed_at: string;
  analysis_source: string;
  content_preview: string;
  cluster_label: string;
  item_kind: 'file' | 'folder' | string;
}

export interface PlanItem {
  file_id: number | null;
  original_path: string;
  original_name: string;
  suggested_name: string;
  category: string;
  proposed_destination: string;
  file_type: string;
  file_size: number;
  confidence: number;
  explanation: string;
  content_preview: string;
  cluster_label: string;
  item_kind: 'file' | 'folder' | string;
  allow_rename: boolean;
  status: string;
  selected: boolean;
  keywords: string[];
}

export interface DuplicateGroup {
  duplicate_type: string;
  similarity_label: string;
  files: FileRecord[];
}

export interface OperationRecord {
  id: number | null;
  file_id: number | null;
  operation_type: string;
  old_path: string;
  new_path: string;
  operation_status: string;
  timestamp: string;
  batch_id: string;
  details: string;
}

export interface ModelStatusInfo {
  repo_id: string;
  complete: boolean;
  installed: boolean;
  approx_size_mb: number;
  required: boolean;
  purpose: string;
  license: string;
  message: string;
}

export interface WorkbenchState {
  stats: {
    total_files: number;
    organized_files: number;
    pending_suggestions: number;
    exact_duplicate_groups: number;
  };
  inbox_path: string;
  organized_path: string;
  inbox_files: string[];
  organized_files: string[];
  files: FileRecord[];
  plan: PlanItem[];
  duplicates: DuplicateGroup[];
  operations: OperationRecord[];
  models: Record<string, ModelStatusInfo>;
  system: {
    os_name: string;
    python_version: string;
    cpu_count: number;
    max_model_budget_mb: number;
    preferred_model_budget_mb: number;
  };
}

export interface SearchHit {
  file: FileRecord;
  score: number;
  match_mode: string;
}

export interface ProjectFileEntry {
  path: string;
  size: number;
  ext: string;
}
