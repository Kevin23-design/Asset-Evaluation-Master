// Xianyu search adapter derived from jackwener/OpenCLI's Apache-2.0 licensed
// clis/xianyu/search.js. The registry/CLI layer was removed so this project can
// call the adapter directly while keeping OpenCLI only as its browser runtime.

const ROWS_PER_PAGE = 30;
const MAX_LIMIT = 60;
const DEFAULT_LIMIT = 20;

export class XianyuSearchError extends Error {
  constructor(code, message, help) {
    super(message);
    this.name = 'XianyuSearchError';
    this.code = code;
    this.help = help;
  }
}

function normalizeLimit(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return DEFAULT_LIMIT;
  return Math.min(MAX_LIMIT, Math.max(1, Math.floor(number)));
}

function buildSearchUrl(query) {
  return `https://www.goofish.com/search?q=${encodeURIComponent(query)}`;
}

function parsePrice(value, label) {
  if (value === undefined || value === null || value === '') return null;
  const number = Number(String(value).trim());
  if (!Number.isFinite(number) || number < 0) {
    throw new XianyuSearchError(
      'ARGUMENT',
      `${label} must be a non-negative number`,
      `For example: ${label}=1000`,
    );
  }
  return number;
}

function buildSearchFilter(minPrice, maxPrice) {
  if (minPrice == null && maxPrice == null) return '';
  const lower = minPrice != null ? minPrice : 0;
  const upper = maxPrice != null ? maxPrice : 99999999;
  return `priceRange:${lower},${upper};`;
}

function buildExtraFilterValue(province, city) {
  if (!province && !city) return '{}';
  return JSON.stringify({
    divisionList: [{ province: province || '', city: city || '' }],
    excludeMultiPlacesSellers: '0',
    extraDivision: '',
  });
}

function buildSearchEvaluate({ keyword, searchFilter, extraFilterValue, fromFilter, maxItems }) {
  return `
    (async () => {
      const clean = (value) => String(value ?? '').replace(/\\s+/g, ' ').trim();
      const cleanFirst = (...values) => values.map(clean).find(Boolean) || '';
      const normalizeImageUrl = (value) => {
        const url = clean(value);
        if (!url) return '';
        if (url.startsWith('//')) return 'https:' + url;
        if (url.startsWith('http://')) return 'https://' + url.slice(7);
        return url;
      };
      const cleanTagList = (value) => {
        const nodes = Array.isArray(value) ? value : [];
        return nodes
          .map((entry) => cleanFirst(entry?.text, entry?.title, entry?.name, entry?.label, entry?.content, entry?.data?.content))
          .filter(Boolean)
          .join(' | ');
      };
      const extractRetCode = (ret) => {
        const first = Array.isArray(ret) ? ret[0] : '';
        return clean(first).split('::')[0] || '';
      };
      const waitFor = async (predicate, timeoutMs = 6000) => {
        const start = Date.now();
        while (Date.now() - start < timeoutMs) {
          if (predicate()) return true;
          await new Promise((resolve) => setTimeout(resolve, 150));
        }
        return false;
      };

      const bodyText = document.body?.innerText || '';
      if (/请先登录|扫码登录|登录后/.test(bodyText)) return { error: 'auth-required' };
      if (/验证码|安全验证|异常访问/.test(bodyText)) return { error: 'blocked' };

      await waitFor(() => window.lib?.mtop?.request);
      if (!window.lib || !window.lib.mtop || typeof window.lib.mtop.request !== 'function') {
        return { error: 'mtop-not-ready' };
      }

      const searchFilter = ${JSON.stringify(searchFilter)};
      const propValueStr = searchFilter ? { searchFilter } : {};
      const rows = ${ROWS_PER_PAGE};
      const maxItems = ${maxItems};
      const maxPages = Math.ceil(maxItems / rows);
      const collected = [];

      for (let page = 1; page <= maxPages && collected.length < maxItems; page += 1) {
        let response;
        try {
          response = await window.lib.mtop.request({
            api: 'mtop.taobao.idlemtopsearch.pc.search',
            data: {
              pageNumber: page,
              keyword: ${JSON.stringify(keyword)},
              fromFilter: ${fromFilter ? 'true' : 'false'},
              rowsPerPage: rows,
              sortValue: '',
              sortField: '',
              customDistance: '',
              gps: '',
              propValueStr,
              customGps: '',
              searchReqFromPage: 'pcSearch',
              extraFilterValue: ${JSON.stringify(extraFilterValue)},
              userPositionJson: '{}',
            },
            type: 'POST',
            v: '1.0',
            dataType: 'json',
            needLogin: false,
            needLoginPC: false,
            sessionOption: 'AutoLoginOnly',
            ecode: 0,
          });
        } catch (error) {
          const ret = error?.ret || [];
          return {
            error: 'mtop-request-failed',
            error_code: extractRetCode(ret),
            error_message: clean(Array.isArray(ret) ? ret.join(' | ') : error?.message || error),
          };
        }

        const retCode = extractRetCode(response?.ret || []);
        if (retCode && retCode !== 'SUCCESS') {
          return {
            error: 'mtop-response-error',
            error_code: retCode,
            error_message: clean((response?.ret || []).join(' | ')),
          };
        }

        if (!response?.data || !Array.isArray(response.data.resultList)) {
          return {
            error: 'malformed-response',
            error_message: 'Xianyu search response did not include a resultList array',
          };
        }

        const list = response.data.resultList;
        if (!list.length) break;

        let pageValidRows = 0;
        let pageMalformedRows = 0;
        for (const entry of list) {
          const itemNode = entry?.data?.item || {};
          const main = itemNode.main || {};
          const args = main.clickParam?.args || {};
          const extra = main.exContent || itemNode.exContent || {};
          const itemId = clean(args.item_id || args.id || '');
          const title = clean(extra.title || extra.detailParams?.title || '');
          if (!itemId || !title) {
            pageMalformedRows += 1;
            continue;
          }
          const priceYuan = clean(args.price || args.displayPrice || '');
          const city = clean(args.p_city || '');
          const area = clean(extra.area || '');
          const tagText = cleanTagList(extra.fishTags || extra.labels || extra.tags || extra.tagList || []);
          collected.push({
            item_id: itemId,
            title,
            image_url: normalizeImageUrl(extra.picUrl),
            price: priceYuan ? ('¥' + priceYuan) : '',
            condition: cleanFirst(extra.condition, extra.stuffStatus, extra.detailParams?.condition),
            brand: cleanFirst(extra.brand, extra.brandName, extra.detailParams?.brand),
            location: city || area,
            badge: cleanFirst(extra.badge, extra.creditText, extra.creditLevel, tagText),
            want: clean(args.wantNum || extra.want || ''),
            url: 'https://www.goofish.com/item?id=' + itemId,
          });
          pageValidRows += 1;
          if (collected.length >= maxItems) break;
        }

        if (!pageValidRows && pageMalformedRows) {
          return {
            error: 'malformed-row',
            error_message: 'Xianyu search result rows were missing item_id or title',
          };
        }

        if (list.length < rows) break;
      }

      return { items: collected };
    })()
  `;
}

function assertSearchResult(result) {
  if (!result || typeof result !== 'object') {
    throw new XianyuSearchError('MALFORMED_RESPONSE', 'Xianyu search returned a malformed response');
  }
  if (result.error === 'auth-required') {
    throw new XianyuSearchError(
      'AUTH_REQUIRED',
      'Xianyu search requires a logged-in browser session',
      'Log into goofish.com in the Browser Bridge Chrome profile and retry.',
    );
  }
  if (result.error === 'blocked') {
    throw new XianyuSearchError('BLOCKED', 'Xianyu returned a verification page or blocked the browser session');
  }
  if (result.error === 'mtop-not-ready') {
    throw new XianyuSearchError('PAGE_NOT_READY', 'Xianyu page did not initialize window.lib.mtop');
  }
  const errorCode = String(result.error_code || '');
  const errorMessage = String(result.error_message || '');
  if (/FAIL_SYS_SESSION_EXPIRED|SESSION_EXPIRED|FAIL_SYS_TOKEN/.test(errorCode)
    || /FAIL_SYS_SESSION_EXPIRED|SESSION_EXPIRED/.test(errorMessage)) {
    throw new XianyuSearchError('AUTH_REQUIRED', 'Xianyu browser session has expired');
  }
  if (result.error) {
    throw new XianyuSearchError(
      'SEARCH_FAILED',
      errorMessage || `Xianyu search request failed: ${result.error}`,
    );
  }
  if (!Array.isArray(result.items)) {
    throw new XianyuSearchError('MALFORMED_RESPONSE', 'Xianyu search response did not include an items array');
  }
}

export async function searchXianyu(query, options = {}, dependencies = {}) {
  const keyword = String(query || '').trim();
  if (!keyword) throw new XianyuSearchError('ARGUMENT', 'Xianyu search query is required');

  const limit = normalizeLimit(options.limit);
  const minPrice = parsePrice(options.minPrice, 'minPrice');
  const maxPrice = parsePrice(options.maxPrice, 'maxPrice');
  if (minPrice != null && maxPrice != null && minPrice > maxPrice) {
    throw new XianyuSearchError('ARGUMENT', 'minPrice cannot be greater than maxPrice');
  }
  const province = String(options.province || '').trim();
  const city = String(options.city || '').trim();
  const searchFilter = buildSearchFilter(minPrice, maxPrice);
  const extraFilterValue = buildExtraFilterValue(province, city);
  const fromFilter = Boolean(searchFilter) || extraFilterValue !== '{}';
  let page = dependencies.page;
  if (!page) {
    if (!dependencies.browserProvider || typeof dependencies.browserProvider.getPage !== 'function') {
      throw new XianyuSearchError(
        'BROWSER_PROVIDER_REQUIRED',
        'Xianyu plugin requires a page or browserProvider',
        'Inject a provider implementing getPage(), such as the built-in opencli-daemon provider.',
      );
    }
    page = await dependencies.browserProvider.getPage({ platform: 'xianyu', options });
  }

  await page.goto(buildSearchUrl(keyword));
  await page.wait(2);
  const result = await page.evaluate(buildSearchEvaluate({
    keyword,
    searchFilter,
    extraFilterValue,
    fromFilter,
    maxItems: limit,
  }));
  assertSearchResult(result);
  return result.items.map((item, index) => ({ rank: index + 1, ...item }));
}

export const xianyuSearchInternals = {
  ROWS_PER_PAGE,
  MAX_LIMIT,
  normalizeLimit,
  buildSearchUrl,
  parsePrice,
  buildSearchFilter,
  buildExtraFilterValue,
  buildSearchEvaluate,
  assertSearchResult,
};
