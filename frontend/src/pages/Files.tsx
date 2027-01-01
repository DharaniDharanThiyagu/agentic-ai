import { useCallback, useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Download,
  Eye,
  FileText,
  FolderOpen,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  bulkDeleteDocuments,
  deleteDocument,
  downloadDocument,
  getDocuments,
  getDocumentStatistics,
  previewDocument,
  renameDocument,
  uploadDocument,
} from "../api/files";
import type { ManagedDocument } from "../types/document";
import { getApiErrorMessage } from "../utils/apiError";
import { useAuth } from "../hooks/useAuth";

const ALLOWED_EXTENSIONS = [
  ".pdf",
  ".doc",
  ".docx",
  ".xls",
  ".xlsx",
  ".csv",
  ".png",
  ".jpg",
  ".jpeg",
];
const MAX_SIZE_BYTES = 25 * 1024 * 1024;

interface UploadItem {
  id: string;
  file: File;
  progress: number;
  status: "uploading" | "success" | "failed" | "cancelled";
  error?: string;
  controller: AbortController;
}

function formatBytes(bytes: number | null): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const exponent = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1,
  );
  return `${(bytes / 1024 ** exponent).toFixed(exponent === 0 ? 0 : 1)} ${units[exponent]}`;
}

export function FilesPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [fileType, setFileType] = useState("");
  const [sort, setSort] = useState<"newest" | "oldest" | "name">("newest");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [dragging, setDragging] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewName, setPreviewName] = useState("");
  const [previewType, setPreviewType] = useState<"pdf" | "image" | null>(null);

  const isManager = user?.roles.includes("admin") ||
    user?.roles.includes("department_manager");

  const documentsQuery = useQuery({
    queryKey: ["documents", search, fileType],
    queryFn: () =>
      getDocuments({
        search: search || undefined,
        file_type: fileType || undefined,
      }),
  });

  const statisticsQuery = useQuery({
    queryKey: ["document-statistics"],
    queryFn: getDocumentStatistics,
  });

  const deleteMutation = useMutation({
    mutationFn: deleteDocument,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      void queryClient.invalidateQueries({ queryKey: ["document-statistics"] });
      setNotice("File deleted.");
    },
  });

  const bulkDeleteMutation = useMutation({
    mutationFn: bulkDeleteDocuments,
    onSuccess: (result) => {
      setSelected(new Set());
      setNotice(`${result.deleted} file(s) deleted.`);
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      void queryClient.invalidateQueries({ queryKey: ["document-statistics"] });
    },
  });

  const documents = useMemo(() => {
    const items = [...(documentsQuery.data ?? [])];
    if (sort === "name") {
      items.sort((left, right) =>
        (left.original_filename ?? left.filename).localeCompare(
          right.original_filename ?? right.filename,
        ),
      );
    } else if (sort === "oldest") {
      items.sort((left, right) =>
        left.created_at.localeCompare(right.created_at),
      );
    } else {
      items.sort((left, right) =>
        right.created_at.localeCompare(left.created_at),
      );
    }
    return items;
  }, [documentsQuery.data, sort]);

  const pageSize = 10;
  const pageCount = Math.max(1, Math.ceil(documents.length / pageSize));
  const visibleDocuments = documents.slice((page - 1) * pageSize, page * pageSize);

  useEffect(() => {
    if (page > pageCount) setPage(pageCount);
  }, [page, pageCount]);

  useEffect(
    () => () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    },
    [previewUrl],
  );

  const startUpload = useCallback(
    async (file: File, existingId?: string) => {
      const extension = `.${file.name.split(".").pop()?.toLowerCase() ?? ""}`;
      let validationError = "";
      if (!ALLOWED_EXTENSIONS.includes(extension)) {
        validationError = "Unsupported file type.";
      } else if (file.size > MAX_SIZE_BYTES) {
        validationError = "File exceeds 25 MB.";
      } else if (file.size === 0) {
        validationError = "File is empty.";
      }

      const controller = new AbortController();
      const id =
        existingId ??
        `${file.name}-${file.size}-${crypto.randomUUID()}`;

      setUploads((current) => {
        const existing = current.find((item) => item.id === id);
        if (existing) {
          return current.map((item) =>
            item.id === id
              ? {
                  ...item,
                  progress: 0,
                  status: validationError ? "failed" : "uploading",
                  error: validationError || undefined,
                  controller,
                }
              : item,
          );
        }
        return [
          ...current,
          {
            id,
            file,
            progress: 0,
            status: validationError ? "failed" : "uploading",
            error: validationError || undefined,
            controller,
          },
        ];
      });

      if (validationError) return;

      try {
        const uploaded = await uploadDocument(
          file,
          (progress) =>
            setUploads((current) =>
              current.map((item) =>
                item.id === id ? { ...item, progress } : item,
              ),
            ),
          controller.signal,
        );
        setUploads((current) =>
          current.map((item) =>
            item.id === id
              ? { ...item, progress: 100, status: "success" }
              : item,
          ),
        );
        setNotice(`${uploaded.original_filename ?? uploaded.filename} uploaded.`);
        queryClient.setQueryData<ManagedDocument[]>(
          ["documents", search, fileType],
          (current) => [uploaded, ...(current ?? [])],
        );
        void queryClient.invalidateQueries({ queryKey: ["documents"] });
        void queryClient.invalidateQueries({ queryKey: ["document-statistics"] });
      } catch (err: unknown) {
        if (controller.signal.aborted) {
          setUploads((current) =>
            current.map((item) =>
              item.id === id ? { ...item, status: "cancelled" } : item,
            ),
          );
        } else {
          setUploads((current) =>
            current.map((item) =>
              item.id === id
                ? {
                    ...item,
                    status: "failed",
                    error: getApiErrorMessage(err, "Upload failed."),
                  }
                : item,
            ),
          );
        }
      }
    },
    [fileType, queryClient, search],
  );

  const addFiles = (files: File[]) => {
    setError("");
    const names = new Set(documents.map((document) =>
      (document.original_filename ?? document.filename).toLowerCase(),
    ));
    for (const file of files) {
      if (names.has(file.name.toLowerCase())) {
        setError(`${file.name} already exists in this department.`);
        continue;
      }
      void startUpload(file);
    }
  };

  async function handleDownload(document: ManagedDocument) {
    try {
      const result = await downloadDocument(document.id);
      const url = URL.createObjectURL(result.blob);
      const link = window.document.createElement("a");
      link.href = url;
      link.download = result.filename;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Could not download the file."));
    }
  }

  async function handlePreview(document: ManagedDocument) {
    try {
      const blob = await previewDocument(document.id);
      if (blob.size === 0) {
        throw new Error("The preview response was empty.");
      }

      const extension = document.file_extension?.toLowerCase() ?? "";
      if (extension === ".pdf") {
        const signature = new Uint8Array(
          await blob.slice(0, 5).arrayBuffer(),
        );
        if (
          String.fromCharCode(...signature) !== "%PDF-" ||
          (blob.type && blob.type !== "application/pdf")
        ) {
          throw new Error("The stored file is not a valid PDF.");
        }
        setPreviewType("pdf");
      } else {
        setPreviewType("image");
      }

      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewName(document.original_filename ?? document.filename);
      setPreviewUrl(URL.createObjectURL(blob));
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Preview is unavailable."));
    }
  }

  function closePreview() {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    setPreviewName("");
    setPreviewType(null);
  }

  async function handleRename(document: ManagedDocument) {
    const nextName = window.prompt(
      "Rename file",
      document.original_filename ?? document.filename,
    );
    if (!nextName || nextName === (document.original_filename ?? document.filename)) return;
    try {
      await renameDocument(document.id, nextName);
      setNotice("File renamed.");
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Could not rename the file."));
    }
  }

  const canPreview = (document: ManagedDocument) =>
    [".pdf", ".png", ".jpg", ".jpeg"].includes(
      document.file_extension?.toLowerCase() ?? "",
    );

  return (
    <div>
      <div className="mb-5 flex items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">File Management</h1>
          <p className="mt-1 text-sm text-slate-400">
            Department-scoped document upload and storage
          </p>
        </div>
      </div>

      {notice && (
        <div className="mb-4 rounded-lg border border-emerald-500/30 bg-emerald-950/30 px-4 py-3 text-sm text-emerald-300">
          {notice}
        </div>
      )}
      {error && (
        <div className="mb-4 rounded-lg border border-red-500/40 bg-red-950/40 px-4 py-3 text-sm text-red-300">
          {error}
        </div>
      )}

      <div className="mb-5 grid gap-3 md:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-sm text-slate-400">Total files</p>
          <p className="mt-2 text-2xl font-semibold">
            {statisticsQuery.data?.total_files ?? 0}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-sm text-slate-400">Storage used</p>
          <p className="mt-2 text-2xl font-semibold">
            {formatBytes(statisticsQuery.data?.total_storage_bytes ?? 0)}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-sm text-slate-400">Uploads today</p>
          <p className="mt-2 text-2xl font-semibold">
            {statisticsQuery.data?.uploads_today ?? 0}
          </p>
        </div>
      </div>

      <div
        onDragEnter={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragOver={(event) => event.preventDefault()}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          addFiles(Array.from(event.dataTransfer.files));
        }}
        className={`mb-5 rounded-xl border-2 border-dashed p-8 text-center transition ${
          dragging
            ? "border-blue-500 bg-blue-950/20"
            : "border-slate-700 bg-slate-900/50"
        }`}
      >
        <Upload className="mx-auto mb-3 h-8 w-8 text-blue-400" />
        <p className="font-medium">Drop files here</p>
        <p className="mt-1 text-sm text-slate-400">
          PDF, DOC, DOCX, XLS, XLSX, CSV, PNG, JPG or JPEG
        </p>
        <label className="mt-4 inline-block cursor-pointer rounded-lg bg-blue-600 px-4 py-2 text-sm text-white">
          Browse files
          <input
            type="file"
            multiple
            accept={ALLOWED_EXTENSIONS.join(",")}
            className="hidden"
            onChange={(event) => {
              addFiles(Array.from(event.target.files ?? []));
              event.target.value = "";
            }}
          />
        </label>
      </div>

      {uploads.length > 0 && (
        <div className="mb-5 space-y-2">
          {uploads.map((item) => (
            <div
              key={item.id}
              className="rounded-lg border border-slate-800 bg-slate-900 p-3"
            >
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{item.file.name}</p>
                  <p className="text-xs text-slate-400">
                    {formatBytes(item.file.size)}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {item.status === "failed" && (
                    <button
                      onClick={() => void startUpload(item.file, item.id)}
                      className="text-amber-400"
                      aria-label={`Retry ${item.file.name}`}
                    >
                      <RefreshCw size={18} />
                    </button>
                  )}
                  {item.status === "uploading" && (
                    <button
                      onClick={() => item.controller.abort()}
                      className="text-slate-400"
                      aria-label={`Cancel ${item.file.name}`}
                    >
                      <X size={18} />
                    </button>
                  )}
                  {item.status === "success" && (
                    <span className="text-xs text-emerald-400">Uploaded</span>
                  )}
                  {item.status === "cancelled" && (
                    <span className="text-xs text-slate-400">Cancelled</span>
                  )}
                </div>
              </div>
              {item.status === "uploading" && (
                <div className="mt-3 h-2 overflow-hidden rounded bg-slate-800">
                  <div
                    className="h-full bg-blue-600 transition-all"
                    style={{ width: `${item.progress}%` }}
                  />
                </div>
              )}
              {item.error && (
                <p className="mt-2 text-xs text-red-400">{item.error}</p>
              )}
            </div>
          ))}
        </div>
      )}

      <div className="mb-4 flex flex-col gap-3 md:flex-row">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <input
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
            placeholder="Search filename"
            className="w-full rounded-lg border border-slate-700 bg-slate-900 py-2 pl-9 pr-3"
          />
        </div>
        <select
          value={fileType}
          onChange={(event) => {
            setFileType(event.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2"
        >
          <option value="">All file types</option>
          {ALLOWED_EXTENSIONS.map((extension) => (
            <option key={extension} value={extension.slice(1)}>
              {extension.slice(1).toUpperCase()}
            </option>
          ))}
        </select>
        <select
          value={sort}
          onChange={(event) =>
            setSort(event.target.value as "newest" | "oldest" | "name")
          }
          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2"
        >
          <option value="newest">Newest</option>
          <option value="oldest">Oldest</option>
          <option value="name">Name</option>
        </select>
      </div>

      {isManager && selected.size > 0 && (
        <div className="mb-3 flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900 px-4 py-3">
          <span className="text-sm">{selected.size} selected</span>
          <button
            onClick={() => {
              if (window.confirm(`Delete ${selected.size} selected file(s)?`)) {
                void bulkDeleteMutation.mutateAsync(Array.from(selected));
              }
            }}
            className="flex items-center gap-2 text-sm text-red-400"
          >
            <Trash2 size={16} />
            Delete selected
          </button>
        </div>
      )}

      {documentsQuery.isLoading ? (
        <div className="rounded-xl border border-slate-800 p-8 text-center text-slate-400">
          Loading files...
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-900 text-slate-400">
              <tr>
                {isManager && <th className="p-3">Select</th>}
                <th className="p-3">File</th>
                <th>Type</th>
                <th>Size</th>
                <th>Status</th>
                <th>Uploaded</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {visibleDocuments.map((document) => (
                <tr key={document.id} className="border-t border-slate-800">
                  {isManager && (
                    <td className="p-3">
                      <input
                        type="checkbox"
                        checked={selected.has(document.id)}
                        onChange={(event) => {
                          setSelected((current) => {
                            const next = new Set(current);
                            if (event.target.checked) next.add(document.id);
                            else next.delete(document.id);
                            return next;
                          });
                        }}
                      />
                    </td>
                  )}
                  <td className="p-3">
                    <div className="flex items-center gap-2">
                      <FileText size={16} className="text-blue-400" />
                      <span>{document.original_filename ?? document.filename}</span>
                    </div>
                  </td>
                  <td>{document.file_extension?.slice(1).toUpperCase() ?? "-"}</td>
                  <td>{formatBytes(document.file_size)}</td>
                  <td>{document.status}</td>
                  <td>
                    {new Date(document.created_at).toLocaleDateString()}
                  </td>
                  <td>
                    <div className="flex items-center gap-3 py-3">
                      {canPreview(document) && (
                        <button
                          onClick={() => void handlePreview(document)}
                          className="text-blue-400"
                          title="Preview"
                        >
                          <Eye size={16} />
                        </button>
                      )}
                      <button
                        onClick={() => void handleDownload(document)}
                        className="text-slate-300"
                        title="Download"
                      >
                        <Download size={16} />
                      </button>
                      {isManager && (
                        <>
                          <button
                            onClick={() => void handleRename(document)}
                            className="text-amber-400"
                            title="Rename"
                          >
                            <FolderOpen size={16} />
                          </button>
                          <button
                            onClick={() => {
                              if (window.confirm(`Delete ${document.original_filename ?? document.filename}?`)) {
                                void deleteMutation.mutateAsync(document.id);
                              }
                            }}
                            className="text-red-400"
                            title="Delete"
                          >
                            <Trash2 size={16} />
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!documents.length && (
            <p className="p-8 text-center text-slate-400">No files found.</p>
          )}
        </div>
      )}

      {documents.length > pageSize && (
        <div className="mt-4 flex items-center justify-end gap-2">
          <button
            disabled={page === 1}
            onClick={() => setPage((current) => current - 1)}
            className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40"
          >
            Previous
          </button>
          <span className="text-sm text-slate-400">
            Page {page} of {pageCount}
          </span>
          <button
            disabled={page === pageCount}
            onClick={() => setPage((current) => current + 1)}
            className="rounded border border-slate-700 px-3 py-2 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      )}

      {previewUrl && previewType && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Preview ${previewName}`}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closePreview();
          }}
        >
          <div className="flex h-[90vh] w-full max-w-6xl flex-col overflow-hidden rounded-xl border border-slate-700 bg-slate-950 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
              <p className="truncate pr-4 text-sm font-medium text-slate-200">
                {previewName}
              </p>
              <button
                type="button"
                onClick={closePreview}
                className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white"
                title="Close preview"
              >
                <X size={18} />
              </button>
            </div>
            <div className="min-h-0 flex-1 bg-slate-900">
              {previewType === "pdf" ? (
                <iframe
                  src={previewUrl}
                  title={previewName}
                  className="h-full w-full"
                />
              ) : (
                <div className="flex h-full items-center justify-center overflow-auto p-4">
                  <img
                    src={previewUrl}
                    alt={previewName}
                    className="max-h-full max-w-full object-contain"
                  />
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
