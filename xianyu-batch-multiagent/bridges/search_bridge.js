#!/usr/bin/env node
import {
  recognizeProductImage,
  runXianyuQuery,
  searchXianyuByImage,
} from '../../xianyu-image-workflow/src/index.js';

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString('utf8');
}

function progress(message) {
  process.stderr.write(`@@PROGRESS@@${message}\n`);
}

try {
  const input = JSON.parse(await readStdin());
  const workerId = String(input.progressWorkerId || 'agent');
  const imageName = String(input.progressImageName || input.image || 'image');
  progress(`[识别] ${workerId} 正在识别 ${imageName}`);
  const recognition = await recognizeProductImage(input);
  const selectedQueries = (recognition.queries || []).slice(0, Number(input.queryCount || 4));
  progress(
    `[识别完成] ${workerId} ${imageName}：${recognition.brand || ''} ${recognition.category || ''}；`
    + `计划查询 ${selectedQueries.length} 轮`,
  );

  let round = 0;
  const report = await searchXianyuByImage(input, {
    recognize: async () => recognition,
    search: async (query, searchOptions) => {
      round += 1;
      progress(`[查询] ${workerId} ${imageName} 第 ${round}/${selectedQueries.length} 轮：${query}`);
      const rows = await runXianyuQuery(query, searchOptions);
      progress(`[查询完成] ${workerId} ${imageName}「${query}」返回 ${rows.length} 条`);
      for (const row of rows.slice(0, 3)) {
        progress(`  ${row.title || '(无标题)'} | ${row.price || '-'} | ${row.url || '-'}`);
      }
      return rows;
    },
  });
  process.stdout.write(JSON.stringify(report));
} catch (error) {
  process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`);
  process.exitCode = 1;
}
