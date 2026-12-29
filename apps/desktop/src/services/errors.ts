import { ApiClientError } from "./apiClient";

export function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiClientError ? err.message : fallback;
}
