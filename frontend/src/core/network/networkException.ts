export class NetworkException extends Error {
  public readonly statusCode: number | undefined;
  public readonly isEngineUnavailable: boolean;

  constructor(message: string, statusCode?: number, isEngineUnavailable = true) {
    super(message);
    this.name = 'NetworkException';
    this.statusCode = statusCode;
    this.isEngineUnavailable = isEngineUnavailable;
  }
}

export function mapErrorToEngineStatus(err: unknown): NetworkException {
  if (err instanceof NetworkException) {
    return err;
  }
  if (err && typeof err === 'object' && 'response' in err) {
    const resp = (err as { response?: { status?: number; data?: { detail?: string } } }).response;
    const status = resp?.status;
    const detail = resp?.data?.detail;
    return new NetworkException(
      detail || `Evaluation service error (HTTP ${status ?? 'unknown'})`,
      status,
      status === undefined || status >= 500
    );
  }
  if (err instanceof Error) {
    return new NetworkException(err.message, undefined, true);
  }
  return new NetworkException('Evaluation engine unavailable', undefined, true);
}

export function getErrorMessage(err: unknown): string {
  return mapErrorToEngineStatus(err).message;
}
