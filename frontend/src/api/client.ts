import axios from "axios";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1";

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000, // AI endpoints can take several seconds
  withCredentials: true, // AI endpoints can take several seconds
  headers: {
    "Content-Type": "application/json",
  },
});

let accessToken: string | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

apiClient.interceptors.request.use((config) => {
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const requestUrl =
      typeof error.config?.url === "string" ? error.config.url : "";
    const isAuthRequest =
      requestUrl.includes("/auth/refresh") ||
      requestUrl.includes("/auth/login") ||
      requestUrl.includes("/auth/logout");

    if (
      error.response?.status === 401 &&
      !error.config?._retry &&
      !isAuthRequest
    ) {
      error.config._retry = true;
      try {
        const { data } = await apiClient.post("/auth/refresh");
        setAccessToken(data.access_token);
        error.config.headers.Authorization = `Bearer ${data.access_token}`;
        return apiClient.request(error.config);
      } catch {
        setAccessToken(null);
        if (window.location.pathname !== "/login") {
          window.location.assign("/login");
        }
      }
    }
    return Promise.reject(error);
  }
);