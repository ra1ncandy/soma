'use strict';
const fs = require('fs');

class SyntaxErr extends Error { constructor(line) { super('syntax'); this.line = line; } }
class RuntimeErr extends Error { constructor(line, msg) { super(msg); this.line = line; this.msg = msg; } }
class ReturnSignal { constructor(v) { this.v = v; } }

const KEYWORDS = new Set(['let', 'fn', 'if', 'else', 'while', 'return', 'print', 'true', 'false', 'and', 'or', 'not']);

function lex(src) {
  const toks = [];
  let i = 0, line = 1;
  const n = src.length;
  const isDigit = (c) => c >= '0' && c <= '9';
  const isStart = (c) => (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c === '_';
  while (i < n) {
    const c = src[i];
    if (c === '\n') { line++; i++; continue; }
    if (c === ' ' || c === '\t' || c === '\r') { i++; continue; }
    if (c === '#') { while (i < n && src[i] !== '\n') i++; continue; }
    if (isDigit(c)) {
      let j = i;
      while (j < n && isDigit(src[j])) j++;
      toks.push({ t: 'int', v: BigInt(src.slice(i, j)), line });
      i = j;
      continue;
    }
    if (isStart(c)) {
      let j = i;
      while (j < n && (isStart(src[j]) || isDigit(src[j]))) j++;
      const w = src.slice(i, j);
      toks.push(KEYWORDS.has(w) ? { t: w, line } : { t: 'id', v: w, line });
      i = j;
      continue;
    }
    if (c === '"') {
      let j = i + 1, out = '';
      for (;;) {
        if (j >= n || src[j] === '\n') throw new SyntaxErr(line);
        const d = src[j];
        if (d === '"') { j++; break; }
        if (d === '\\') {
          const e = src[j + 1];
          if (e === 'n') out += '\n';
          else if (e === 't') out += '\t';
          else if (e === '"') out += '"';
          else if (e === '\\') out += '\\';
          else throw new SyntaxErr(line);
          j += 2;
        } else { out += d; j++; }
      }
      toks.push({ t: 'str', v: out, line });
      i = j;
      continue;
    }
    const two = src.slice(i, i + 2);
    if (two === '==' || two === '!=' || two === '<=' || two === '>=') { toks.push({ t: two, line }); i += 2; continue; }
    if ('+-*/%<>=()[]{},;'.includes(c)) { toks.push({ t: c, line }); i++; continue; }
    throw new SyntaxErr(line);
  }
  return toks;
}

function parse(toks) {
  let p = 0, fnDepth = 0;
  const lastLine = toks.length ? toks[toks.length - 1].line : 1;
  const peek = () => toks[p];
  const at = (t) => p < toks.length && toks[p].t === t;
  const fail = () => { throw new SyntaxErr(p < toks.length ? toks[p].line : lastLine); };
  const expect = (t) => { if (!at(t)) fail(); return toks[p++]; };

  function stmt() {
    if (p >= toks.length) fail();
    const t = peek();
    switch (t.t) {
      case 'let': {
        p++;
        const name = expect('id').v;
        expect('=');
        const e = expr();
        expect(';');
        return { k: 'let', name, e };
      }
      case 'print': { p++; const e = expr(); expect(';'); return { k: 'print', e }; }
      case 'if': return ifStmt();
      case 'while': { p++; const cond = expr(); const body = block(); return { k: 'while', cond, body, line: t.line }; }
      case 'fn': {
        p++;
        const name = expect('id').v;
        expect('(');
        const params = [];
        if (!at(')')) {
          params.push(expect('id').v);
          while (at(',')) { p++; params.push(expect('id').v); }
        }
        expect(')');
        fnDepth++;
        const body = block();
        fnDepth--;
        return { k: 'fn', name, params, body };
      }
      case 'return': {
        if (fnDepth === 0) fail();
        p++;
        let e = null;
        if (!at(';')) e = expr();
        expect(';');
        return { k: 'return', e };
      }
      case '{': return block();
      case 'id':
        if (p + 1 < toks.length && toks[p + 1].t === '=') {
          p += 2;
          const e = expr();
          expect(';');
          return { k: 'assign', name: t.v, e, line: t.line };
        }
      // fall through
      default: {
        const e = expr();
        expect(';');
        return { k: 'expr', e };
      }
    }
  }
  function ifStmt() {
    const t = expect('if');
    const cond = expr();
    const then = block();
    let els = null;
    if (at('else')) {
      p++;
      els = at('if') ? ifStmt() : block();
    }
    return { k: 'if', cond, then, els, line: t.line };
  }
  function block() {
    expect('{');
    const stmts = [];
    while (!at('}')) {
      if (p >= toks.length) fail();
      stmts.push(stmt());
    }
    p++;
    return { k: 'block', stmts };
  }
  function expr() { return orExpr(); }
  function orExpr() {
    let l = andExpr();
    while (at('or')) { const t = toks[p++]; const r = andExpr(); l = { k: 'or', l, r, line: t.line }; }
    return l;
  }
  function andExpr() {
    let l = notExpr();
    while (at('and')) { const t = toks[p++]; const r = notExpr(); l = { k: 'and', l, r, line: t.line }; }
    return l;
  }
  function notExpr() {
    if (at('not')) { const t = toks[p++]; return { k: 'not', e: notExpr(), line: t.line }; }
    return cmpExpr();
  }
  const CMP = new Set(['==', '!=', '<', '<=', '>', '>=']);
  function cmpExpr() {
    const l = addExpr();
    if (p < toks.length && CMP.has(toks[p].t)) {
      const t = toks[p++];
      const r = addExpr();
      if (p < toks.length && CMP.has(toks[p].t)) fail();
      return { k: 'bin', op: t.t, l, r, line: t.line };
    }
    return l;
  }
  function addExpr() {
    let l = mulExpr();
    while (at('+') || at('-')) { const t = toks[p++]; const r = mulExpr(); l = { k: 'bin', op: t.t, l, r, line: t.line }; }
    return l;
  }
  function mulExpr() {
    let l = unary();
    while (at('*') || at('/') || at('%')) { const t = toks[p++]; const r = unary(); l = { k: 'bin', op: t.t, l, r, line: t.line }; }
    return l;
  }
  function unary() {
    if (at('-')) { const t = toks[p++]; return { k: 'neg', e: unary(), line: t.line }; }
    return postfix();
  }
  function postfix() {
    let e = primary();
    for (;;) {
      if (at('(')) {
        const t = toks[p++];
        const args = [];
        if (!at(')')) {
          args.push(expr());
          while (at(',')) { p++; args.push(expr()); }
        }
        expect(')');
        e = { k: 'call', callee: e, args, line: t.line };
      } else if (at('[')) {
        const t = toks[p++];
        const idx = expr();
        expect(']');
        e = { k: 'index', obj: e, idx, line: t.line };
      } else break;
    }
    return e;
  }
  function primary() {
    if (p >= toks.length) fail();
    const t = toks[p];
    switch (t.t) {
      case 'int': p++; return { k: 'lit', v: t.v };
      case 'str': p++; return { k: 'lit', v: t.v };
      case 'true': p++; return { k: 'lit', v: true };
      case 'false': p++; return { k: 'lit', v: false };
      case 'id': p++; return { k: 'var', name: t.v, line: t.line };
      case '(': { p++; const e = expr(); expect(')'); return e; }
      case '[': {
        p++;
        const items = [];
        while (!at(']')) {
          items.push(expr());
          if (at(',')) p++; else break;
        }
        expect(']');
        return { k: 'list', items };
      }
      default: fail();
    }
  }
  const prog = [];
  while (p < toks.length) prog.push(stmt());
  return prog;
}

// ---- evaluation ----------------------------------------------------------------------------
class Env {
  constructor(parent) { this.vars = new Map(); this.parent = parent; }
  find(name) { for (let e = this; e; e = e.parent) if (e.vars.has(name)) return e; return null; }
}

const cps = (s) => Array.from(s);
const isInt = (v) => typeof v === 'bigint';
const isStr = (v) => typeof v === 'string';
const isList = (v) => Array.isArray(v);
const isFn = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

function display(v, nested) {
  if (isInt(v)) return v.toString();
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (isStr(v)) {
    if (!nested) return v;
    return '"' + v.replace(/[\\"\n\t]/g, (c) => ({ '\\': '\\\\', '"': '\\"', '\n': '\\n', '\t': '\\t' })[c]) + '"';
  }
  if (isList(v)) return '[' + v.map((x) => display(x, true)).join(', ') + ']';
  return v.builtin ? '<builtin ' + v.name + '>' : '<fn ' + v.name + '>';
}

function equal(a, b) {
  if (isList(a) && isList(b)) return a.length === b.length && a.every((x, i) => equal(x, b[i]));
  if (isList(a) || isList(b)) return false;
  return a === b;
}

function cmpStr(a, b) {
  const x = cps(a), y = cps(b);
  const m = Math.min(x.length, y.length);
  for (let i = 0; i < m; i++) {
    const d = x[i].codePointAt(0) - y[i].codePointAt(0);
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

function floorDiv(a, b) {
  let q = a / b;
  if ((a % b !== 0n) && ((a < 0n) !== (b < 0n))) q -= 1n;
  return q;
}

function makeBuiltins() {
  const B = (name, arity, fn) => ({ builtin: true, name, arity, fn });
  const mm = 'type mismatch', inv = 'invalid argument';
  return [
    B('len', 1, (a) => { if (isStr(a[0])) return BigInt(cps(a[0]).length); if (isList(a[0])) return BigInt(a[0].length); throw mm; }),
    B('str', 1, (a) => display(a[0], false)),
    B('int', 1, (a) => {
      if (isInt(a[0])) return a[0];
      if (!isStr(a[0])) throw mm;
      if (!/^-?[0-9]+$/.test(a[0])) throw inv;
      return BigInt(a[0]);
    }),
    B('push', 2, (a) => { if (!isList(a[0])) throw mm; return a[0].concat([a[1]]); }),
    B('range', 1, (a) => {
      if (!isInt(a[0])) throw mm;
      if (a[0] < 0n) throw inv;
      const out = [];
      for (let i = 0n; i < a[0]; i++) out.push(i);
      return out;
    }),
    B('substr', 3, (a) => {
      if (!isStr(a[0]) || !isInt(a[1]) || !isInt(a[2])) throw mm;
      const c = cps(a[0]);
      if (a[1] < 0n || a[1] > a[2] || a[2] > BigInt(c.length)) throw inv;
      return c.slice(Number(a[1]), Number(a[2])).join('');
    }),
  ];
}

function run(prog, out) {
  const globals = new Env(null);
  for (const b of makeBuiltins()) globals.vars.set(b.name, b);
  let depth = 0;

  function ev(e, env) {
    switch (e.k) {
      case 'lit': return e.v;
      case 'var': {
        const f = env.find(e.name);
        if (!f) throw new RuntimeErr(e.line, 'undefined variable ' + e.name);
        return f.vars.get(e.name);
      }
      case 'list': return e.items.map((x) => ev(x, env));
      case 'neg': {
        const v = ev(e.e, env);
        if (!isInt(v)) throw new RuntimeErr(e.line, 'type mismatch');
        return -v;
      }
      case 'not': {
        const v = ev(e.e, env);
        if (typeof v !== 'boolean') throw new RuntimeErr(e.line, 'type mismatch');
        return !v;
      }
      case 'and':
      case 'or': {
        const l = ev(e.l, env);
        if (typeof l !== 'boolean') throw new RuntimeErr(e.line, 'type mismatch');
        if (e.k === 'and' ? !l : l) return l;
        const r = ev(e.r, env);
        if (typeof r !== 'boolean') throw new RuntimeErr(e.line, 'type mismatch');
        return r;
      }
      case 'bin': {
        const l = ev(e.l, env), r = ev(e.r, env);
        const err = (m) => new RuntimeErr(e.line, m);
        if (e.op === '/' || e.op === '%') { if (isInt(r) && r === 0n) throw err('division by zero'); }
        switch (e.op) {
          case '==': return equal(l, r);
          case '!=': return !equal(l, r);
          case '+':
            if (isInt(l) && isInt(r)) return l + r;
            if (isStr(l) && isStr(r)) return l + r;
            if (isList(l) && isList(r)) return l.concat(r);
            throw err('type mismatch');
          case '<': case '<=': case '>': case '>=': {
            let d;
            if (isInt(l) && isInt(r)) d = l < r ? -1 : l > r ? 1 : 0;
            else if (isStr(l) && isStr(r)) d = cmpStr(l, r);
            else throw err('type mismatch');
            return e.op === '<' ? d < 0 : e.op === '<=' ? d <= 0 : e.op === '>' ? d > 0 : d >= 0;
          }
          default:
            if (!isInt(l) || !isInt(r)) throw err('type mismatch');
            if (e.op === '-') return l - r;
            if (e.op === '*') return l * r;
            if (r === 0n) throw err('division by zero');
            if (e.op === '/') return floorDiv(l, r);
            return l - floorDiv(l, r) * r;
        }
      }
      case 'index': {
        const o = ev(e.obj, env), i = ev(e.idx, env);
        if (!(isList(o) || isStr(o)) || !isInt(i)) throw new RuntimeErr(e.line, 'type mismatch');
        if (isList(o)) {
          if (i < 0n || i >= BigInt(o.length)) throw new RuntimeErr(e.line, 'index out of range');
          return o[Number(i)];
        }
        const c = cps(o);
        if (i < 0n || i >= BigInt(c.length)) throw new RuntimeErr(e.line, 'index out of range');
        return c[Number(i)];
      }
      case 'call': {
        const f = ev(e.callee, env);
        if (!isFn(f)) throw new RuntimeErr(e.line, 'not a function');
        const args = e.args.map((x) => ev(x, env));
        if (f.builtin) {
          if (args.length !== f.arity) throw new RuntimeErr(e.line, 'wrong number of arguments');
          try { return f.fn(args); } catch (x) {
            if (typeof x === 'string') throw new RuntimeErr(e.line, x);
            throw x;
          }
        }
        if (args.length !== f.params.length) throw new RuntimeErr(e.line, 'wrong number of arguments');
        if (depth >= 200) throw new RuntimeErr(e.line, 'stack overflow');
        depth++;
        const scope = new Env(f.env);
        f.params.forEach((n, i) => scope.vars.set(n, args[i]));
        try {
          execBlock(f.body.stmts, scope);
          return 0n;
        } catch (x) {
          if (x instanceof ReturnSignal) return x.v;
          throw x;
        } finally {
          depth--;
        }
      }
    }
    throw new Error('bad node ' + e.k);
  }

  function execBlock(stmts, env) { for (const s of stmts) exec(s, env); }

  function cond(e, env, line) {
    const v = ev(e, env);
    if (typeof v !== 'boolean') throw new RuntimeErr(line, 'type mismatch');
    return v;
  }

  function exec(s, env) {
    switch (s.k) {
      case 'let': env.vars.set(s.name, ev(s.e, env)); return;
      case 'assign': {
        const v = ev(s.e, env);
        const f = env.find(s.name);
        if (!f) throw new RuntimeErr(s.line, 'assignment to undefined variable ' + s.name);
        f.vars.set(s.name, v);
        return;
      }
      case 'print': out.push(display(ev(s.e, env), false) + '\n'); return;
      case 'expr': ev(s.e, env); return;
      case 'block': execBlock(s.stmts, new Env(env)); return;
      case 'if':
        if (cond(s.cond, env, s.line)) exec(s.then, env);
        else if (s.els) exec(s.els, env);
        return;
      case 'while':
        while (cond(s.cond, env, s.line)) exec(s.body, env);
        return;
      case 'fn': env.vars.set(s.name, { name: s.name, params: s.params, body: s.body, env }); return;
      case 'return': throw new ReturnSignal(s.e ? ev(s.e, env) : 0n);
    }
  }

  execBlock(prog, globals);
}

function main() {
  const args = process.argv.slice(2);
  if (args.length !== 1) { process.stderr.write('usage: node mica.js FILE\n'); process.exit(2); }
  let src;
  try { src = fs.readFileSync(args[0], 'utf8'); } catch (e) { process.stderr.write('cannot read ' + args[0] + '\n'); process.exit(2); }
  let prog;
  try { prog = parse(lex(src)); } catch (e) {
    if (e instanceof SyntaxErr) { process.stderr.write('syntax error at line ' + e.line + '\n'); process.exit(2); }
    throw e;
  }
  const out = [];
  let code = 0, msg = '';
  try { run(prog, out); } catch (e) {
    if (e instanceof RuntimeErr) { code = 1; msg = 'runtime error at line ' + e.line + ': ' + e.msg + '\n'; } else throw e;
  }
  fs.writeSync(1, out.join(''));
  if (msg) fs.writeSync(2, msg);
  process.exit(code);
}

main();
