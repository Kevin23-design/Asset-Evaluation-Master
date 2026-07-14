import * as fs from 'node:fs/promises';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';

export const DEFAULT_CONFIG_PATH = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  '..',
  'config.local.json',
);

function optional(value) {
  return value === undefined || value === null || value === '' ? undefined : value;
}

export function flattenConfig(config = {}) {
  const qwen = config.qwen || {};
  const search = config.search || {};
  const filters = search.filters || {};
  const browser = config.browser || {};
  return Object.fromEntries(Object.entries({
    apiKey: optional(qwen.apiKey),
    model: optional(qwen.model),
    baseUrl: optional(qwen.baseUrl),
    timeoutMs: optional(qwen.timeoutMs),
    queryCount: optional(search.queryCount),
    perQuery: optional(search.perQuery),
    limit: optional(search.limit),
    continueOnError: search.continueOnError === undefined ? undefined : Boolean(search.continueOnError),
    minPrice: optional(filters.minPrice),
    maxPrice: optional(filters.maxPrice),
    province: optional(filters.province),
    city: optional(filters.city),
    browserDaemonUrl: optional(browser.daemonUrl),
    browserCommandTimeoutMs: optional(browser.commandTimeoutMs),
    browserSession: optional(browser.session),
    browserIdleTimeout: optional(browser.idleTimeout),
    browserContextId: optional(browser.contextId),
    browserPreferredContextId: optional(browser.preferredContextId),
    browserWindowMode: optional(browser.windowMode),
  }).filter(([, value]) => value !== undefined));
}

export async function loadWorkflowConfig(configPath) {
  const resolvedPath = path.resolve(configPath || process.env.XIANYU_IMAGE_CONFIG || DEFAULT_CONFIG_PATH);
  let text;
  try {
    text = await fs.readFile(resolvedPath, 'utf8');
  } catch (error) {
    if (error?.code === 'ENOENT') {
      throw new Error(`Config file not found: ${resolvedPath}. Copy config.example.json to config.local.json.`);
    }
    throw error;
  }
  let config;
  try {
    config = JSON.parse(text);
  } catch (error) {
    throw new Error(`Config file is not valid JSON: ${resolvedPath}`, { cause: error });
  }
  if (!config || typeof config !== 'object' || Array.isArray(config)) {
    throw new Error(`Config root must be an object: ${resolvedPath}`);
  }
  return { path: resolvedPath, raw: config, options: flattenConfig(config) };
}
