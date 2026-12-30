import { apiClient } from "./client";
import type {
  ManagedUser,
  PaginatedUsers,
  UserCreateRequest,
  UserListFilters,
  UserUpdateRequest,
} from "../types/user";

export async function getUsers(filters: UserListFilters = {}): Promise<PaginatedUsers> {
  const { data } = await apiClient.get<PaginatedUsers>("/users", { params: filters });
  return data;
}

export async function getUserById(userId: string): Promise<ManagedUser> {
  const { data } = await apiClient.get<ManagedUser>(`/users/${userId}`);
  return data;
}

export async function createUser(payload: UserCreateRequest): Promise<ManagedUser> {
  const { data } = await apiClient.post<ManagedUser>("/users", payload);
  return data;
}

export async function updateUser(
  userId: string,
  payload: UserUpdateRequest,
): Promise<ManagedUser> {
  const { data } = await apiClient.patch<ManagedUser>(`/users/${userId}`, payload);
  return data;
}

export async function updateUserStatus(
  userId: string,
  isActive: boolean,
): Promise<{ id: string; is_active: boolean }> {
  const { data } = await apiClient.patch(`/users/${userId}/status`, null, {
    params: { is_active: isActive },
  });
  return data;
}

export async function resetUserPassword(
  userId: string,
  newPassword: string,
): Promise<{ status: string }> {
  const { data } = await apiClient.post(`/users/${userId}/reset-password`, {
    new_password: newPassword,
  });
  return data;
}

export async function deleteUser(userId: string): Promise<void> {
  await apiClient.delete(`/users/${userId}`);
}
