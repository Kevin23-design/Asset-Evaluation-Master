import * as fs from 'node:fs/promises';
import * as path from 'node:path';
import {
  getPlatformPlugin,
  listPlatformPlugins,
  registerPlatformPlugin,
  searchPlatform,
} from './platforms/registry.js';
import { xianyuPlugin } from './platforms/xianyu/index.js';

if (!getPlatformPlugin(xianyuPlugin.id)) registerPlatformPlugin(xianyuPlugin);

export { listPlatformPlugins, registerPlatformPlugin, searchPlatform };

const DEFAULT_BASE_URL = 'https://dashscope.aliyuncs.com/compatible-mode/v1';
const DEFAULT_MODEL = 'qwen3.6-flash';
const MAX_IMAGE_BYTES = 7 * 1024 * 1024;

const MIME_TYPES = new Map([
  ['.bmp', 'image/bmp'],
  ['.heic', 'image/heic'],
  ['.heif', 'image/heif'],
  ['.jpeg', 'image/jpeg'],
  ['.jpg', 'image/jpeg'],
  ['.png', 'image/png'],
  ['.tif', 'image/tiff'],
  ['.tiff', 'image/tiff'],
  ['.webp', 'image/webp'],
]);

const RECOGNITION_PROMPT = `识别图片中可能正在出售的二手商品，并生成适合闲鱼站内检索的多种候选关键词。需要考虑图片主体可能是整机、配件、支架或套装，不要只给出一种判断。搜索词应贴近卖家标题，覆盖品牌型号、常用简称、品类名和可能的配件名；不要机械添加“二手”或“闲鱼”字样，因为搜索平台本身已经是二手市场。只输出一个 JSON 对象，不要输出 Markdown。JSON 字段必须为：category（最可能的商品类别，字符串）、brand（品牌，无法确认时为空字符串）、model（型号，无法确认时为空字符串）、color（颜色）、visible_text（可见文字数组）、features（关键特征数组）、queries（5 到 8 条去重后的中文闲鱼搜索词数组，按匹配可能性从高到低排列）、confidence（0 到 1 的数字）、description（简短中文描述）。不要把不确定的信息当成事实。`;

function positiveInt(value, fallback, max, name) {
  const number = value === undefined || value === null || value === '' ? fallback : Number(value);
  if (!Number.isInteger(number) || number <= 0 || number > max) {
    throw new Error(`${name} must be an integer between 1 and ${max}`);
  }
  return number;
}

function isHttpUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:';
  } catch {
    return false;
  }
}

async function imageToDataUrl(image) {
  const value = String(image || '').trim();
  if (!value) throw new Error('image is required');
  if (isHttpUrl(value)) return value;

  const filePath = path.resolve(value);
  const mime = MIME_TYPES.get(path.extname(filePath).toLowerCase());
  if (!mime) throw new Error(`Unsupported image format: ${path.extname(filePath) || '(none)'}`);
  const stat = await fs.stat(filePath).catch((error) => {
    if (error?.code === 'ENOENT') throw new Error(`Image file not found: ${filePath}`);
    throw error;
  });
  if (!stat.isFile()) throw new Error(`Image path is not a file: ${filePath}`);
  if (stat.size > MAX_IMAGE_BYTES) {
    throw new Error(`Image exceeds 7 MB Base64 input limit: ${filePath}`);
  }
  const content = await fs.readFile(filePath);
  return `data:${mime};base64,${content.toString('base64')}`;
}

function parseJsonObject(text, label) {
  const cleaned = String(text || '').trim()
    .replace(/^```(?:json)?\s*/i, '')
    .replace(/\s*```$/, '');
  let value;
  try {
    value = JSON.parse(cleaned);
  } catch {
    throw new Error(`${label} returned invalid JSON: ${cleaned.slice(0, 300)}`);
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error(`${label} JSON root must be an object`);
  }
  return value;
}

export async function recognizeProductImage(options = {}, dependencies = {}) {
  const fetchImpl = dependencies.fetchImpl || globalThis.fetch;
  if (typeof fetchImpl !== 'function') throw new Error('fetch is unavailable');
  const apiKey = String(options.apiKey || process.env.DASHSCOPE_API_KEY || '').trim();
  if (!apiKey) throw new Error('DASHSCOPE_API_KEY is not set');
  const model = String(options.model || DEFAULT_MODEL).trim();
  const baseUrl = String(options.baseUrl || process.env.DASHSCOPE_BASE_URL || DEFAULT_BASE_URL).replace(/\/+$/, '');
  const timeoutMs = positiveInt(options.timeoutMs, 60_000, 600_000, 'timeoutMs');
  const imageUrl = await imageToDataUrl(options.image);

  const response = await fetchImpl(`${baseUrl}/chat/completions`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${apiKey}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      model,
      messages: [{
        role: 'user',
        content: [
          { type: 'image_url', image_url: { url: imageUrl } },
          { type: 'text', text: options.prompt || RECOGNITION_PROMPT },
        ],
      }],
      response_format: { type: 'json_object' },
      stream: false,
    }),
    signal: AbortSignal.timeout(timeoutMs),
  });

  const raw = await response.text();
  let payload;
  try {
    payload = JSON.parse(raw);
  } catch {
    throw new Error(`Qwen API returned invalid JSON (HTTP ${response.status})`);
  }
  if (!response.ok) {
    throw new Error(`Qwen API request failed: ${payload?.error?.message || payload?.message || `HTTP ${response.status}`}`);
  }
  const recognition = parseJsonObject(payload?.choices?.[0]?.message?.content, 'Qwen API');
  recognition.queries = [...new Set(
    (Array.isArray(recognition.queries) ? recognition.queries : [])
      .map((query) => String(query).trim())
      .filter(Boolean),
  )];
  return recognition;
}

export async function runPlatformQuery(platformId, query, options = {}) {
  return searchPlatform(platformId, query, options, {
    browserProvider: options.browserProvider,
    page: options.page,
  });
}

export async function runXianyuQuery(query, options = {}) {
  return runPlatformQuery('xianyu', query, options);
}

export async function searchSecondHandByImage(options = {}, dependencies = {}) {
  const startedAt = Date.now();
  const platformId = String(options.platform || 'xianyu').trim();
  if (!getPlatformPlugin(platformId)) throw new Error(`platform plugin is not registered: ${platformId}`);
  const queryCount = positiveInt(options.queryCount, 4, 8, 'queryCount');
  const perQuery = positiveInt(options.perQuery, 8, 20, 'perQuery');
  const finalLimit = positiveInt(options.limit, 30, 60, 'limit');
  const recognize = dependencies.recognize || recognizeProductImage;
  const search = dependencies.search
    || ((query, searchOptions) => runPlatformQuery(platformId, query, searchOptions));

  const recognition = await recognize(options, dependencies);
  const generatedQueries = [...new Set(
    (Array.isArray(recognition.queries) ? recognition.queries : [])
      .map((query) => String(query).trim())
      .filter(Boolean),
  )];
  const selectedQueries = generatedQueries.slice(0, queryCount);
  if (!selectedQueries.length) throw new Error(`Qwen returned no usable search queries for ${platformId}`);

  const deduplicated = new Map();
  const rounds = [];
  let totalRawResults = 0;
  for (let index = 0; index < selectedQueries.length; index += 1) {
    const query = selectedQueries[index];
    const roundStartedAt = Date.now();
    try {
      const rows = await search(query, {
        limit: perQuery,
        minPrice: options.minPrice,
        maxPrice: options.maxPrice,
        province: options.province,
        city: options.city,
        browserDaemonUrl: options.browserDaemonUrl,
        browserCommandTimeoutMs: options.browserCommandTimeoutMs,
        browserSession: options.browserSession,
        browserIdleTimeout: options.browserIdleTimeout,
        browserContextId: options.browserContextId,
        browserPreferredContextId: options.browserPreferredContextId,
        browserWindowMode: options.browserWindowMode,
        browserProvider: options.browserProvider,
        page: options.page,
      });
      if (!Array.isArray(rows)) throw new Error('search dependency must return an array');
      totalRawResults += rows.length;
      let newUniqueCount = 0;
      let duplicateCount = 0;
      for (const row of rows) {
        const itemId = String(row?.item_id || '').trim();
        if (!itemId) continue;
        const existing = deduplicated.get(itemId);
        if (existing) {
          duplicateCount += 1;
          if (!existing.matched_queries.includes(query)) {
            existing.matched_queries.push(query);
            existing.query_hits.push({ query, rank: row.rank ?? null });
          }
          continue;
        }
        newUniqueCount += 1;
        deduplicated.set(itemId, {
          ...row,
          matched_queries: [query],
          query_hits: [{ query, rank: row.rank ?? null }],
        });
      }
      rounds.push({
        round: index + 1,
        query,
        status: rows.length ? 'completed' : 'empty',
        requested_limit: perQuery,
        returned_count: rows.length,
        new_unique_count: newUniqueCount,
        duplicate_count: duplicateCount,
        duration_ms: Date.now() - roundStartedAt,
      });
    } catch (error) {
      rounds.push({
        round: index + 1,
        query,
        status: 'failed',
        requested_limit: perQuery,
        returned_count: 0,
        new_unique_count: 0,
        duplicate_count: 0,
        duration_ms: Date.now() - roundStartedAt,
        error: error instanceof Error ? error.message : String(error),
      });
      if (!options.continueOnError) break;
    }
  }

  const uniqueResults = [...deduplicated.values()];
  const results = uniqueResults.slice(0, finalLimit).map((row, index) => ({ ...row, rank: index + 1 }));
  return {
    meta: {
      platform: platformId,
      image: String(options.image || ''),
      model: String(options.model || DEFAULT_MODEL),
      generated_queries: generatedQueries,
      selected_queries: selectedQueries,
      planned_rounds: selectedQueries.length,
      completed_rounds: rounds.filter((round) => round.status !== 'failed').length,
      failed_rounds: rounds.filter((round) => round.status === 'failed').length,
      per_query: perQuery,
      final_limit: finalLimit,
      total_raw_results: totalRawResults,
      unique_results: uniqueResults.length,
      returned_results: results.length,
      duration_ms: Date.now() - startedAt,
      rounds,
    },
    recognition,
    results,
  };
}

export async function searchXianyuByImage(options = {}, dependencies = {}) {
  return searchSecondHandByImage({ ...options, platform: 'xianyu' }, dependencies);
}

export const defaults = {
  baseUrl: DEFAULT_BASE_URL,
  model: DEFAULT_MODEL,
  queryCount: 4,
  perQuery: 8,
  limit: 30,
  timeoutMs: 60_000,
};
