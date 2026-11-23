export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly runId?: string,
  ) {
    super(message);
  }
}

export async function requireSuccess(response: Response): Promise<Response> {
  if (response.ok) return response;

  const payload = await response.json().catch(() => null);
  throw new ApiError(
    response.status,
    typeof payload?.error?.code === "string" ? payload.error.code : "HTTP_ERROR",
    typeof payload?.error?.message === "string"
      ? payload.error.message
      : "Сервис временно недоступен.",
    typeof payload?.run_id === "string" ? payload.run_id : undefined,
  );
}

export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : "Не удалось связаться с сервером.";
}
