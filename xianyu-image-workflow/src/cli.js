#!/usr/bin/env node
import { searchXianyuByImage } from './index.js';
import { loadWorkflowConfig } from './config.js';

function parseArgs(argv) {
  const options = {};
  const map = {
    '--model': 'model',
    '--query-count': 'queryCount',
    '--per-query': 'perQuery',
    '--limit': 'limit',
    '--timeout': 'timeoutSeconds',
    '--min-price': 'minPrice',
    '--max-price': 'maxPrice',
    '--province': 'province',
    '--city': 'city',
    '--config': 'configPath',
  };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith('--') && !options.image) {
      options.image = token;
      continue;
    }
    const key = map[token];
    if (!key) throw new Error(`Unknown argument: ${token}`);
    const value = argv[++index];
    if (value === undefined) throw new Error(`Missing value for ${token}`);
    options[key] = value;
  }
  if (!options.image) throw new Error('Usage: node src/cli.js <image> [--config config.local.json] [--model qwen3.7-plus] [--query-count 4] [--per-query 8] [--limit 30]');
  if (options.timeoutSeconds !== undefined) options.timeoutMs = Number(options.timeoutSeconds) * 1000;
  return options;
}

try {
  const cliOptions = parseArgs(process.argv.slice(2));
  const loaded = await loadWorkflowConfig(cliOptions.configPath);
  const report = await searchXianyuByImage({
    ...loaded.options,
    ...cliOptions,
    configPath: loaded.path,
  });
  report.meta.config_path = loaded.path;
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
} catch (error) {
  process.stderr.write(`${JSON.stringify({
    ok: false,
    error: error instanceof Error ? error.message : String(error),
  }, null, 2)}\n`);
  process.exitCode = 1;
}
