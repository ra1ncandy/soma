'use strict';
// Logger settings from [log]: level (debug|info|warn|error, default info), json (boolean).

const LEVELS = ['debug', 'info', 'warn', 'error'];

function loggerOptions(cfg) {
  const level = String(cfg.get('log.level', 'info')).toLowerCase();
  if (!LEVELS.includes(level)) throw new Error(`bad log level ${level}`);
  return { level, json: cfg.get('log.json', false) === true, rank: LEVELS.indexOf(level) };
}

module.exports = { loggerOptions };
