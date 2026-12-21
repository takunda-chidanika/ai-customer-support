import { HttpErrorResponse } from '@angular/common/http';

/** The message the API sent back (FastAPI `detail`), or a fallback. */
export function errorMessage(error: unknown, fallback = 'Something went wrong'): string {
  if (error instanceof HttpErrorResponse) {
    const detail = error.error?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail.length) return detail.map((d) => d.msg).join('. ');
    if (error.status === 0) return 'The API is not reachable';
  }
  return fallback;
}
