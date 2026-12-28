export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

type UnauthorizedHandler = () => void;

let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

export interface ApiOptions {
  method?: string;
  json?: unknown;
  redirectOn401?: boolean;
}

function extractError(payload: unknown, status: number): { message: string; code?: string } {
  let message: string | undefined;
  let code: string | undefined;

  if (typeof payload === 'string' && payload.trim() !== '') {
    message = payload.trim();
  } else if (payload && typeof payload === 'object') {
    const obj = payload as Record<string, unknown>;
    const detail = obj.detail ?? obj.error ?? obj;
    if (typeof detail === 'string') {
      message = detail;
    } else if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => {
          if (item && typeof item === 'object') {
            const entry = item as Record<string, unknown>;
            const msg = typeof entry.msg === 'string' ? entry.msg : typeof entry.message === 'string' ? entry.message : '';
            const loc = Array.isArray(entry.loc) ? entry.loc.map((part) => String(part)).join('.') : '';
            return [loc, msg].filter((part) => part !== '').join('：');
          }
          return String(item);
        })
        .filter((part) => part !== '');
      if (parts.length > 0) {
        message = `参数校验失败：${parts.join('；')}`;
      }
    } else if (detail && typeof detail === 'object') {
      const entry = detail as Record<string, unknown>;
      if (typeof entry.code === 'string') code = entry.code;
      if (typeof entry.message === 'string') message = entry.message;
      else if (typeof entry.msg === 'string') message = entry.msg;
    }
    if (!message && typeof obj.message === 'string') message = obj.message;
    if (!message && typeof obj.error_description === 'string') message = obj.error_description;
    if (!code && typeof obj.code === 'string') code = obj.code;
  }

  if (!message) {
    if (status === 401) message = '未登录或登录已过期';
    else if (status === 403) message = '没有权限执行该操作';
    else if (status === 404) message = '请求的资源不存在';
    else message = `请求失败（HTTP ${status}）`;
  }
  return { message, code };
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { method = 'GET', json, redirectOn401 = true } = options;
  const headers: Record<string, string> = { Accept: 'application/json' };
  const init: RequestInit = { method, credentials: 'include', headers };
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(json);
  }

  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError('网络错误：无法连接服务器，请稍后重试', 0);
  }

  const text = await response.text();
  let payload: unknown;
  if (text !== '') {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    const info = extractError(payload, response.status);
    if (response.status === 401 && redirectOn401) {
      unauthorizedHandler?.();
    }
    throw new ApiError(info.message, response.status, info.code);
  }

  if (payload === undefined) return undefined as T;
  return payload as T;
}
