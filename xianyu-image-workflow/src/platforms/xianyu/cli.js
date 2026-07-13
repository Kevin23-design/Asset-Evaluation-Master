#!/usr/bin/env node
import { loadWorkflowConfig } from '../../config.js';
import { xianyuPlugin } from './index.js';

function parseArgs(argv) {
  const options = {};
  const map = {
    '--limit': 'limit',
    '--min-price': 'minPrice',
    '--max-price': 'maxPrice',
    '--province': 'province',
    '--city': 'city',
    '--config': 'configPath',
  };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith('--') && !options.query) {
      options.query = token;
      continue;
    }
    const key = map[token];
    if (!key) throw new Error(`Unknown argument: ${token}`);
    const value = argv[++index];
    if (value === undefined) throw new Error(`Missing value for ${token}`);
    options[key] = value;
  }
  if (!options.query) {
    throw new Error('Usage: node src/platforms/xianyu/cli.js <query> [--limit 10] [--min-price 100] [--city 上海]');
  }
  return options;
}

try {
  const cli = parseArgs(process.argv.slice(2));
  const loaded = await loadWorkflowConfig(cli.configPath);
  const rows = await xianyuPlugin.search(cli.query, { ...loaded.options, ...cli });
  process.stdout.write(`${JSON.stringify(rows, null, 2)}\n`);
} catch (error) {
  process.stderr.write(`${JSON.stringify({
    ok: false,
    error: error instanceof Error ? error.message : String(error),
    code: error?.code,
    help: error?.help,
  }, null, 2)}\n`);
  process.exitCode = 1;
}
