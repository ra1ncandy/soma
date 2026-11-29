'use strict';
// deploykit show [DIR]       print the effective configuration as JSON
// deploykit get KEY [DIR]    print one value (strings raw, everything else as JSON)
// deploykit plan [DIR]       print the deployment plan as JSON
// DIR defaults to the current directory. Errors print "error: <message>" to stderr, exit status 1.

const { loadConfig } = require('./config');
const { plan } = require('./deploy');

function main(argv, io) {
  const out = (io && io.stdout) || process.stdout;
  const err = (io && io.stderr) || process.stderr;
  const env = (io && io.env) || process.env;
  const [cmd, ...rest] = argv;
  try {
    if (cmd === 'show') {
      out.write(JSON.stringify(loadConfig(rest[0] || '.', { env }).toObject(), null, 2) + '\n');
    } else if (cmd === 'get') {
      if (!rest[0]) throw new Error('get needs a key');
      const v = loadConfig(rest[1] || '.', { env }).get(rest[0]);
      if (v === undefined) throw new Error(`no such key: ${rest[0]}`);
      out.write((typeof v === 'string' ? v : JSON.stringify(v)) + '\n');
    } else if (cmd === 'plan') {
      out.write(JSON.stringify(plan(loadConfig(rest[0] || '.', { env }))) + '\n');
    } else {
      throw new Error(`unknown command: ${cmd}`);
    }
    return 0;
  } catch (e) {
    err.write(`error: ${e.message}\n`);
    return 1;
  }
}

module.exports = { main };
