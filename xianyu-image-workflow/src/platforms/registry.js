const plugins = new Map();

function assertPlugin(plugin) {
  if (!plugin || typeof plugin !== 'object') throw new Error('platform plugin must be an object');
  if (!String(plugin.id || '').trim()) throw new Error('platform plugin id is required');
  if (typeof plugin.search !== 'function') throw new Error(`platform plugin ${plugin.id} must implement search()`);
}

export function registerPlatformPlugin(plugin, options = {}) {
  assertPlugin(plugin);
  const id = String(plugin.id).trim();
  if (plugins.has(id) && !options.replace) throw new Error(`platform plugin already registered: ${id}`);
  plugins.set(id, Object.freeze({ ...plugin, id }));
  return plugins.get(id);
}

export function getPlatformPlugin(id) {
  return plugins.get(String(id || '').trim());
}

export function listPlatformPlugins() {
  return [...plugins.values()].map(({ id, name, capabilities = [] }) => ({ id, name, capabilities }));
}

export async function searchPlatform(id, query, options = {}, context = {}) {
  const plugin = getPlatformPlugin(id);
  if (!plugin) throw new Error(`platform plugin is not registered: ${id}`);
  return plugin.search(query, options, context);
}

export function clearPlatformPlugins() {
  plugins.clear();
}
