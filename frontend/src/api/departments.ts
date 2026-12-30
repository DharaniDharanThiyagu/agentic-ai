import { apiClient } from "./client";
import type {
  Department,
  DepartmentCreateRequest,
  DepartmentUpdateRequest,
} from "../types/department";

export async function getDepartments(): Promise<Department[]> {
  const { data } = await apiClient.get<Department[]>("/departments");
  return data;
}

export async function getDepartmentById(departmentId: string): Promise<Department> {
  const { data } = await apiClient.get<Department>(`/departments/${departmentId}`);
  return data;
}

export async function createDepartment(
  payload: DepartmentCreateRequest,
): Promise<Department> {
  const { data } = await apiClient.post<Department>("/departments", payload);
  return data;
}

export async function updateDepartment(
  departmentId: string,
  payload: DepartmentUpdateRequest,
): Promise<Department> {
  const { data } = await apiClient.patch<Department>(
    `/departments/${departmentId}`,
    payload,
  );
  return data;
}

export async function deleteDepartment(departmentId: string): Promise<void> {
  await apiClient.delete(`/departments/${departmentId}`);
}
