const DEFAULT_DAEMON_URL = 'http://127.0.0.1:19825';
const DEFAULT_COMMAND_TIMEOUT_MS = 120_000;

let commandSequence = 0;

export class BrowserProviderError extends Error {
  constructor(code, message, help) {
    super(message);
    this.name = 'BrowserProviderError';
    this.code = code;
    this.help = help;
  }
}

function commandId() {
  commandSequence += 1;
  return `asset_eval_${process.pid}_${Date.now()}_${commandSequence}`;
}

function normalizeOptions(options = {}) {
  const timeoutMs = Number(options.browserCommandTimeoutMs || DEFAULT_COMMAND_TIMEOUT_MS);
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new BrowserProviderError('ARGUMENT', 'browserCommandTimeoutMs must be a positive number');
  }
  const windowMode = String(options.browserWindowMode || 'background');
  if (windowMode !== 'background' && windowMode !== 'foreground') {
    throw new BrowserProviderError('ARGUMENT', 'browserWindowMode must be background or foreground');
  }
  return {
    daemonUrl: String(options.browserDaemonUrl || DEFAULT_DAEMON_URL).replace(/\/+$/, ''),
    session: String(options.browserSession || 'site:xianyu').trim() || 'site:xianyu',
    idleTimeout: Number(options.browserIdleTimeout || 120),
    contextId: String(options.browserContextId || '').trim() || undefined,
    preferredContextId: String(options.browserPreferredContextId || '').trim() || undefined,
    windowMode,
    timeoutMs,
  };
}

async function requestJson(url, init, timeoutMs) {
  let response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        'X-OpenCLI': '1',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...init?.headers,
      },
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch (error) {
    throw new BrowserProviderError(
      'BROWSER_DAEMON_UNAVAILABLE',
      `Cannot reach Browser Bridge daemon at ${url}: ${error?.message || error}`,
      'Start a compatible Browser Bridge host, or inject another browserProvider into the platform plugin.',
    );
  }
  const text = await response.text();
  let payload;
  try {
    payload = text ? JSON.parse(text) : {};
  } catch {
    throw new BrowserProviderError('BROWSER_DAEMON_RESPONSE', `Browser Bridge returned invalid JSON (HTTP ${response.status})`);
  }
  if (!response.ok) {
    throw new BrowserProviderError(
      'BROWSER_DAEMON_HTTP',
      payload?.error || `Browser Bridge request failed with HTTP ${response.status}`,
      payload?.errorHint,
    );
  }
  return payload;
}

class DaemonBrowserPage {
  constructor(options) {
    this.options = normalizeOptions(options);
    this.pageId = undefined;
  }

  async assertReady() {
    const query = this.options.contextId ? `?contextId=${encodeURIComponent(this.options.contextId)}` : '';
    const status = await requestJson(`${this.options.daemonUrl}/status${query}`, { method: 'GET' }, 3_000);
    if (!status.extensionConnected || status.profileRequired || status.profileDisconnected) {
      throw new BrowserProviderError(
        'BROWSER_BRIDGE_NOT_READY',
        'Browser Bridge daemon is running but no usable browser profile is connected',
        'Open the Browser Bridge extension and connect the Chrome profile logged into goofish.com.',
      );
    }
  }

  async send(action, extra = {}) {
    const timeoutSeconds = Math.ceil(this.options.timeoutMs / 1000);
    const body = {
      id: commandId(),
      action,
      session: this.options.session,
      surface: 'adapter',
      siteSession: 'persistent',
      idleTimeout: this.options.idleTimeout,
      windowMode: this.options.windowMode,
      timeout: timeoutSeconds,
      deadlineAt: Date.now() + this.options.timeoutMs,
      ...(this.options.contextId && { contextId: this.options.contextId }),
      ...(this.options.preferredContextId && { preferredContextId: this.options.preferredContextId }),
      ...(this.pageId && { page: this.pageId }),
      ...extra,
    };
    const result = await requestJson(
      `${this.options.daemonUrl}/command`,
      { method: 'POST', body: JSON.stringify(body) },
      this.options.timeoutMs + 10_000,
    );
    if (!result.ok) {
      throw new BrowserProviderError(
        result.errorCode || 'BROWSER_COMMAND',
        result.error || `Browser command failed: ${action}`,
        result.errorHint,
      );
    }
    if (result.page) this.pageId = result.page;
    return result.data;
  }

  async goto(url) {
    await this.send('navigate', { url });
  }

  async wait(seconds) {
    await new Promise((resolve) => setTimeout(resolve, Number(seconds) * 1000));
  }

  async evaluate(code) {
    return this.send('exec', { code });
  }
}

export function createOpenCliDaemonProvider(defaultOptions = {}) {
  const pages = new Map();
  return {
    id: 'opencli-daemon',
    async getPage(request = {}) {
      const options = { ...defaultOptions, ...request.options };
      const normalized = normalizeOptions(options);
      const key = JSON.stringify(normalized);
      if (!pages.has(key)) {
        const page = new DaemonBrowserPage(options);
        await page.assertReady();
        pages.set(key, page);
      }
      return pages.get(key);
    },
  };
}

export const defaultBrowserProvider = createOpenCliDaemonProvider();
