import type { DiagnosticsResponse, HealthResponse, StatusResponse } from "../types/system";

export class ApiClientError extends Error {
  readonly statusCode: number | null;

  constructor(message: string, statusCode: number | null = null) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
  }
}

export interface AetherTransport {
  getHealth(): Promise<HealthResponse>;
  getStatus(): Promise<StatusResponse>;
  getDiagnostics(): Promise<DiagnosticsResponse>;
}

async function fetchJson<T>(url: string, protectedEndpoint: boolean): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (protectedEndpoint) {
    headers["X-Aether-UI"] = "1";
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method: "GET",
      headers,
      credentials: "omit",
    });
  } catch {
    throw new ApiClientError("Brak połączenia z lokalnym backendem AETHER.");
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) {
        detail = payload.detail;
      }
    } catch {
      // Keep generic HTTP error when response body is not JSON.
    }
    throw new ApiClientError(detail, response.status);
  }

  return (await response.json()) as T;
}

/**
 * Default Etap 1 transport: relative requests served through the local
 * Node/Vite proxy (or future native host), keeping auth tokens out of browser JS.
 */
export const httpTransport: AetherTransport = {
  getHealth: () => fetchJson<HealthResponse>("/health", false),
  getStatus: () => fetchJson<StatusResponse>("/api/v1/status", true),
  getDiagnostics: () => fetchJson<DiagnosticsResponse>("/api/v1/diagnostics", true),
};
