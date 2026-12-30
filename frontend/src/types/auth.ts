export interface AuthUser {
  id: string;
  full_name: string;
  email: string;
  employee_id: string;
  department_id: string | null;
  roles: string[];
  is_active: boolean;
  must_change_password: boolean;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthUser;
}

export interface RefreshResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface SetupStatusResponse {
  needs_setup: boolean;
  bootstrap_configured: boolean;
}

export interface BootstrapRequest {
  full_name: string;
  email: string;
  employee_id: string;
  password: string;
  department_name: string;
}
