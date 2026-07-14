import { defaultBrowserProvider } from '../../browser/opencli-daemon-provider.js';
import { searchXianyu } from './search.js';

export const xianyuPlugin = Object.freeze({
  id: 'xianyu',
  name: '闲鱼',
  capabilities: ['keyword-search', 'price-filter', 'region-filter'],
  async search(query, options = {}, context = {}) {
    return searchXianyu(query, options, {
      browserProvider: context.browserProvider || defaultBrowserProvider,
      page: context.page,
    });
  },
});
