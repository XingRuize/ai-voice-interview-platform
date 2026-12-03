/** HTTP client with request IDs, timeout handling, and normalised errors. */

export class ApiRequestError extends Error {
  constructor(message, {status = 0, code = 'REQUEST_FAILED', requestId = '', retryable = false} = {}) {
    super(message);
    this.name = 'ApiRequestError';
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.retryable = retryable;
  }
}

export function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

export function requestId() {
  return globalThis.crypto?.randomUUID?.() || `web-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export async function api(path, options = {}) {
  if (location.protocol === 'file:') {
    throw new ApiRequestError(
      '打开方式不正确：请先双击启动程序，再从 http://127.0.0.1:8765 进入平台。',
      {code: 'FILE_MODE'},
    );
  }
  const requestOptions = {...options};
  const timeoutMs = requestOptions.timeoutMs ?? (
    path.endsWith('/audio') ? 300000 : path.endsWith('/answer') ? 120000 : 70000
  );
  delete requestOptions.timeoutMs;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const headers = new Headers(requestOptions.headers || {});
  headers.set('X-Request-Id', requestId());
  requestOptions.headers = headers;
  requestOptions.signal = controller.signal;

  let response;
  let text = '';
  try {
    response = await fetch(path, requestOptions);
    text = await response.text();
  } catch (error) {
    if (error?.name === 'AbortError') {
      throw new ApiRequestError(
        `本机服务处理超时（已等待${Math.round(timeoutMs / 1000)}秒）。请检查语音模型是否仍在运行。`,
        {code: 'TIMEOUT', retryable: true},
      );
    }
    throw new ApiRequestError(
      '无法连接本机访谈服务。请不要关闭启动窗口，并确认地址栏是 http://127.0.0.1:8765。',
      {code: 'NETWORK', retryable: true},
    );
  } finally {
    clearTimeout(timer);
  }

  let body = {};
  try { body = text ? JSON.parse(text) : {}; } catch {}
  const id = body.request_id || response.headers.get('X-Request-Id') || '';
  if (!response.ok) {
    throw new ApiRequestError(
      body.error || `请求失败 ${response.status}${id ? `（编号 ${id}）` : ''}`,
      {status: response.status, code: 'HTTP', requestId: id, retryable: response.status >= 500},
    );
  }
  return body;
}

