import { apiClient } from "./client";
import type {
  AuthUser,
  BootstrapRequest,
  LoginRequest,
  LoginResponse,
  RefreshResponse,
  SetupStatusResponse,
} from "../types/auth";

export async function login(payload: LoginRequest): Promise<LoginResponse> {
  const { data } = await apiClient.post<LoginResponse>("/auth/login", payload);
  return data;
}

export async function refreshToken(): Promise<RefreshResponse> {
  const { data } = await apiClient.post<RefreshResponse>("/auth/refresh");
  return data;
}

export async function logout(): Promise<void> {
  await apiClient.post("/auth/logout");
}

export async function getCurrentUser(): Promise<AuthUser> {
  const { data } = await apiClient.get<AuthUser>("/auth/me");
  return data;
}

export async function getSetupStatus(): Promise<SetupStatusResponse> {
  const { data } = await apiClient.get<SetupStatusResponse>("/auth/setup/status");
  return data;
}

export async function bootstrapAdmin(
  payload: BootstrapRequest,
  bootstrapToken: string,
): Promise<{ status: string; email: string; department: string }> {
  const { data } = await apiClient.post("/auth/bootstrap", payload, {
    headers: { "X-Bootstrap-Token": bootstrapToken },
  });
  return data;
}

export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<{ status: string }> {
  const { data } = await apiClient.post("/auth/change-password", {
    current_password: currentPassword,
    new_password: newPassword,
  });
  return data;
}
