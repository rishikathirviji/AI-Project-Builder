export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '')
  .trim()
  .replace(/\/+$/, '');

const RETRY_DELAY_MS = 1500;
const NETWORK_UNAVAILABLE_MESSAGE =
  'Unable to reach the backend server (it may be waking up from sleep). Please retry in a few seconds.';

export class UnauthorizedError extends Error {
  constructor(message = 'Session expired. Please sign in again.') {
    super(message);
    this.name = 'UnauthorizedError';
  }
}

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError';
}

function waitWithAbort(ms: number, signal?: AbortSignal | null): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(new DOMException('Aborted', 'AbortError'));
  }
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export async function fetchWithRetry(
  url: string,
  init?: RequestInit
): Promise<Response> {
  const fullUrl = `${API_BASE_URL}${url}`;
  try {
    return await fetch(fullUrl, init);
  } catch (err) {
    if (isAbortError(err) || init?.signal?.aborted || !(err instanceof TypeError)) {
      throw err;
    }

    await waitWithAbort(RETRY_DELAY_MS, init?.signal);

    try {
      return await fetch(fullUrl, init);
    } catch (retryErr) {
      if (isAbortError(retryErr) || init?.signal?.aborted) {
        throw retryErr;
      }
      if (retryErr instanceof TypeError) {
        throw new Error(NETWORK_UNAVAILABLE_MESSAGE);
      }
      throw retryErr;
    }
  }
}

export async function parseApiError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as {
      error?: {
        message?: string;
        details?: Array<{ field?: string; message?: string }>;
      };
      detail?: string;
    };
    if (body.error?.details?.length) {
      return body.error.details
        .map((d) => (d.field ? `${d.field}: ${d.message}` : d.message))
        .filter(Boolean)
        .join('; ');
    }
    if (body.error?.message) return body.error.message;
    if (typeof body.detail === 'string') return body.detail;
  } catch {
    // Ignore non-JSON body
  }
  return `Request failed with status ${response.status}`;
}

export async function requestJson<T>(
  url: string,
  token?: string,
  init?: RequestInit
): Promise<T> {
  const response = await fetchWithRetry(url, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    const msg = await parseApiError(response);
    if (response.status === 401 && token) {
      throw new UnauthorizedError(msg);
    }
    throw new Error(msg);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export async function requestBlob(url: string, token: string): Promise<Blob> {
  const response = await fetchWithRetry(url, {
    method: 'GET',
    headers: { Authorization: `Bearer ${token}` },
  });

  if (!response.ok) {
    const msg = await parseApiError(response);
    if (response.status === 401) {
      throw new UnauthorizedError(msg);
    }
    throw new Error(msg);
  }

  return response.blob();
}
