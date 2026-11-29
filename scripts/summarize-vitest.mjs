// Résume un rapport JSON de Vitest : compteurs et, pour chaque échec,
// le nom complet du test et son message.
import fs from 'node:fs';

const file = process.argv[2];
let report;
try {
  report = JSON.parse(fs.readFileSync(file, 'utf8'));
} catch {
  console.log(`(rapport ${file} illisible ou absent)`);
  process.exit(0);
}

const label = file.split(/[\\/]/).pop();
console.log(
  `\n### ${label}: ${report.numPassedTests ?? 0} passed, ${report.numFailedTests ?? 0} failed, ${report.numTotalTests ?? 0} total`,
);

for (const suite of report.testResults ?? []) {
  for (const test of suite.assertionResults ?? []) {
    if (test.status !== 'failed') continue;
    console.log(`- ${test.fullName || test.title || '(sans nom)'}`);
    const message = (test.failureMessages ?? []).join('\n').slice(0, 4000);
    if (message) {
      console.log(
        message
          .split('\n')
          .map((line) => `    ${line}`)
          .join('\n'),
      );
    }
  }
}
