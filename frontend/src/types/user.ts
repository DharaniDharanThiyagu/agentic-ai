export interface ManagedUser {
  id: string;
  full_name: string;
  email: string;
  employee_id: string;
  department_id: string | null;
  department_name: string | null;
  roles: string[];
  is_active: boolean;
  must_change_password?: boolean;
  last_login_at?: string | null;
  created_at?: string;
}

export interface UserCreateRequest {
  full_name: string;
  email: string;
  employee_id: string;
  department_id: string;
  role_slug: "admin" | "department_manager" | "employee";
  temporary_password: string;
  is_active: boolean;
}

export interface UserUpdateRequest {
  full_name?: string;
  email?: string;
  employee_id?: string;
  department_id?: string;
  role_slug?: "admin" | "department_manager" | "employee";
  is_active?: boolean;
}

export interface PaginatedUsers {
  items: ManagedUser[];
  page: number;
  page_size: number;
  total: number;
}

export interface UserListFilters {
  page?: number;
  page_size?: number;
  search?: string;
  department_id?: string;
  role?: string;
  is_active?: boolean;
}
