import { apiClient } from "./client";
import type {
  DocumentListFilters,
  DocumentStatistics,
  ManagedDocument,
} from "../types/document";

export async function getDocuments(
  filters: DocumentListFilters = {},
): Promise<ManagedDocument[]> {
  const { data } = await apiClient.get<ManagedDocument[]>("/documents", {
    params: filters,
  });
  return data;
}

export async function getDocumentStatistics(): Promise<DocumentStatistics> {
  const { data } = await apiClient.get<DocumentStatistics>(
    "/documents/statistics",
  );
  return data;
}

export async function uploadDocument(
  file: File,
  onProgress: (percent: number) => void,
  signal?: AbortSignal,
): Promise<ManagedDocument> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await apiClient.post<ManagedDocument>(
    "/documents/upload",
    formData,
    {
      headers: { "Content-Type": "multipart/form-data" },
      signal,
      onUploadProgress: (event) => {
        if (event.total) {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      },
    },
  );
  return data;
}

export async function renameDocument(
  documentId: string,
  filename: string,
): Promise<ManagedDocument> {
  const { data } = await apiClient.put<ManagedDocument>(
    `/documents/${documentId}`,
    { filename },
  );
  return data;
}

export async function deleteDocument(documentId: string): Promise<void> {
  await apiClient.delete(`/documents/${documentId}`);
}

export async function bulkDeleteDocuments(
  documentIds: string[],
): Promise<{ deleted: number; failed: Array<{ document_id: string; detail: string }> }> {
  const { data } = await apiClient.post("/documents/bulk/delete", {
    document_ids: documentIds,
  });
  return data;
}

export async function previewDocument(documentId: string): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(
    `/documents/${documentId}/preview`,
    { responseType: "blob" },
  );
  return data;
}

export async function downloadDocument(
  documentId: string,
): Promise<{ blob: Blob; filename: string }> {
  const response = await apiClient.get<Blob>(
    `/documents/${documentId}/download`,
    { responseType: "blob" },
  );
  const disposition = response.headers["content-disposition"];
  const match =
    typeof disposition === "string"
      ? /filename\*=UTF-8''([^;]+)/i.exec(disposition)
      : null;
  const filename = match ? decodeURIComponent(match[1]) : "download";
  return { blob: response.data, filename };
}
