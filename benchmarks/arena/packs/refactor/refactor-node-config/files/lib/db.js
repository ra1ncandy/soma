'use strict';
// Database settings: [db] host, port, name, user, password (password optional).

function connectionString(cfg) {
  const host = cfg.get('db.host', 'localhost');
  const port = Number(cfg.get('db.port', 5432));
  const name = cfg.get('db.name');
  const user = cfg.get('db.user', 'app');
  if (!name) throw new Error('db.name is required');
  const pw = cfg.get('db.password');
  const auth = pw ? `${user}:${encodeURIComponent(String(pw))}` : user;
  return `postgres://${auth}@${host}:${port}/${name}`;
}

module.exports = { connectionString };
