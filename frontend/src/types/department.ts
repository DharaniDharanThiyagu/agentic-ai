export interface Department {
  id: string;
  name: string;
  code: string;
  description?: string | null;
  is_active: boolean;
  active_user_count: number;
}

export interface DepartmentCreateRequest {
  name: string;
  code: string;
  description?: string | null;
  is_active: boolean;
}

export interface DepartmentUpdateRequest {
  name?: string;
  code?: string;
  description?: string | null;
  is_active?: boolean;
}
