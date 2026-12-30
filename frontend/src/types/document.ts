export interface ManagedDocument {
  id: string;
  filename: string;
  original_filename: string | null;
  stored_filename: string | null;
  file_extension: string | null;
  file_size: number | null;
  content_type: string;
  status: string;
  chunk_count: number;
  department_id: string | null;
  uploaded_by_user_id: string | null;
  created_at: string;
  updated_at: string | null;
  is_deleted: boolean;
}

export interface DocumentListFilters {
  search?: string;
  department_id?: string;
  file_type?: string;
}

export interface DocumentStatistics {
  total_files: number;
  total_storage_bytes: number;
  uploads_today: number;
  recent_uploads: Array<{
    id: string;
    filename: string;
    uploaded_at: string;
  }>;
}
