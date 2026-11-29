import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ws = sys.argv[1]
cases = []  # (name, source, stdout, stderr, exit)


def T(src, out="", err="", code=0):
    cases.append((src, out, err, code))


def RT(src, out, line, msg):
    cases.append((src, out, "runtime error at line %d: %s\n" % (line, msg), 1))


def SE(src, line):
    cases.append((src, "", "syntax error at line %d\n" % line, 2))


def prints(*exprs):
    """one `print` per expression; expected output given separately by the caller"""
    return "\n".join("print %s;" % e for e in exprs) + "\n"


# ---- arithmetic -----------------------------------------------------------------------------------
T(prints("1 + 2 * 3", "(1 + 2) * 3", "10 - 4 - 3", "2 * 3 % 4", "-2 * 3", "- -3", "--3", "100 / 7 / 2", "2 - -2", "7 - 2 * 3 + 1"),
  "7\n9\n3\n2\n-6\n3\n3\n7\n4\n2\n")
T(prints("7 / 2", "7 % 2", "-7 / 2", "-7 % 2", "7 / -2", "7 % -2", "-7 / -2", "-7 % -2", "0 / 5", "0 % 5", "6 / 3", "-6 / 3", "-6 % 3", "1 / 3", "-1 / 3", "-1 % 3", "5 % 5"),
  "3\n1\n-4\n1\n-4\n-1\n3\n-1\n0\n0\n2\n-2\n0\n0\n-1\n2\n0\n")
T("let f = 1; let i = 1;\nwhile i <= 25 { f = f * i; i = i + 1; }\nprint f;\nlet x = 1; i = 0;\nwhile i < 100 { x = x * 2; i = i + 1; }\nprint x;\nprint x * x - 1;\n",
  "15511210043330985984000000\n1267650600228229401496703205376\n1606938044258990275541962092341162602522202993782792835301375\n")
T("print 123456789012345678901234567890 + 1;\nprint 007;\nprint 0;\nprint -0;\nprint 99999999999999999999 / 3;\nprint -99999999999999999999 % 7;\n",
  "123456789012345678901234567891\n7\n0\n0\n33333333333333333333\n6\n")
T("let i = 0; let s = 0;\nwhile i < 200000 { s = s + i; i = i + 1; }\nprint s;\n", "19999900000\n")
# ---- strings -------------------------------------------------------------------------------------------
T('print "a" + "b";\nprint "x\\ty\\\\z\\"q";\nprint "line1\\nline2";\nprint "";\nprint "a" + "" + "b";\nprint "tab\\there" + "!";\n',
  'ab\nx\ty\\z"q\nline1\nline2\n\nab\ntab\there!\n')
T('print len("héllo");\nprint len("\U0001F600a");\nprint substr("\U0001F600ab", 1, 3);\nprint "\U0001F600"[0];\nprint "é\U0001F600x"[1] + "|";\nprint len("");\n',
  "5\n2\nab\n\U0001F600\n\U0001F600|\n0\n")
T(prints('"a" < "b"', '"abc" < "abd"', '"ab" < "abc"', '"" < "a"', '"b" < "abc"', '"Z" < "a"', '"a" <= "a"', '"a" > "A"', '"abc" >= "abd"',
         '"ﬁ" < "\U0001F600"', '"\U0001F600" < "ﬁ"', '"\U0001F600" > "￿"', '"\U0001F600a" < "\U0001F600b"'),
  "true\ntrue\ntrue\ntrue\nfalse\ntrue\ntrue\ntrue\nfalse\ntrue\nfalse\ntrue\ntrue\n")
T(prints('1 < 2', '2 <= 2', '3 > 4', '3 >= 4', '-1 < 0', '10 > 9', '1 == 1', '1 == "1"', 'true == true', 'true == false', '"a" == "a"', '"a" != "b"',
         '[1, [2, "a"]] == [1, [2, "a"]]', '[1, 2] == [1, 2, 3]', '[] == []', '0 == false', '[] == 0', '[1] != [1]', '"" == []', '1 != 2', '[[]] == [[]]', '[1,2] == [2,1]'),
  "true\ntrue\nfalse\nfalse\ntrue\ntrue\ntrue\nfalse\ntrue\nfalse\ntrue\ntrue\ntrue\nfalse\ntrue\nfalse\nfalse\nfalse\nfalse\ntrue\ntrue\nfalse\n")
T("fn f() { } fn g() { }\nprint f == f;\nprint f == g;\nprint len == len;\nprint len == str;\nprint f != g;\nlet h = f;\nprint h == f;\nprint [f] == [f];\nprint f == 0;\n",
  "true\nfalse\ntrue\nfalse\ntrue\ntrue\ntrue\nfalse\n")
# ---- logic -----------------------------------------------------------------------------------------------
T(prints("true and false", "false or true", "not true", "not false", "not 1 < 2", "not 1 == 1", "true or false and false", "(true or false) and false", "false and false or true",
         "not not true", "1 < 2 and 2 < 3", "1 < 2 and not 3 < 2", "false or false"),
  "false\ntrue\nfalse\ntrue\nfalse\nfalse\ntrue\nfalse\ntrue\ntrue\ntrue\ntrue\nfalse\n")
T('fn boom() { print "boom"; return true; }\nprint false and boom();\nprint true or boom();\nprint true and boom();\nprint false or boom();\n',
  "false\ntrue\nboom\ntrue\nboom\ntrue\n")
T("print false and 1;\nprint true or 1;\nprint false and (1 / 0 == 0);\n", "false\ntrue\nfalse\n")
# ---- variables and scope -----------------------------------------------------------------------------------
T("let x = 1;\n{ let x = 2; print x; x = 3; print x; }\nprint x;\nlet y = 1; { y = 5; }\nprint y;\nlet a = 1; let a = a + 1; print a;\n{ { let z = 7; print z; } }\n"
  "let r = 1; { let r = r + 1; print r; } print r;\n", "2\n3\n1\n5\n2\n7\n2\n1\n")
T("let x = 1;\nfn f() { let x = 10; { let x = 100; print x; } print x; }\nf();\nprint x;\nwhile x < 3 { let t = x * 2; x = x + 1; print t; }\nprint x;\n",
  "100\n10\n1\n2\n4\n3\n")
RT("{ let inner = 1; }\nprint inner;\n", "", 2, "undefined variable inner")
RT("let x = 1;\nif true { let w = 5; }\nprint w;\n", "", 3, "undefined variable w")
RT("print 1;\nlet q = q + 1;\n", "1\n", 2, "undefined variable q")
RT("x = 1;\n", "", 1, "assignment to undefined variable x")
RT("print 1;\n{ let a = 1; }\na = 2;\nprint 3;\n", "1\n", 3, "assignment to undefined variable a")
RT("print 1;\nprint x;\nprint 2;\n", "1\n", 2, "undefined variable x")
RT("fn f() { return y; }\nlet y = 1;\nprint f();\nfn g() { return zz; }\nprint g();\n", "1\n", 4, "undefined variable zz")
# ---- functions and closures -------------------------------------------------------------------------------
T("fn make() { let n = 0; fn inc() { n = n + 1; return n; } return inc; }\nlet c = make(); let d = make();\nprint c(); print c(); print d(); print c();\n", "1\n2\n1\n3\n")
T("let v = 1; fn show() { return v; }\nv = 2;\nprint show();\n", "2\n")
T("let fs = []; let i = 0;\nwhile i < 3 { let j = i; fn f() { return j * 10; } fs = push(fs, f); i = i + 1; }\nprint fs[0](); print fs[1](); print fs[2]();\n", "0\n10\n20\n")
T("fn adder(n) { fn a(x) { return x + n; } return a; }\nprint adder(3)(4);\nprint adder(1)(2) + adder(10)(20);\nlet add5 = adder(5);\nprint add5(1);\nfn apply(f, x) { return f(x); }\nfn dbl(x) { return x * 2; }\nprint apply(dbl, 4);\nprint apply(adder(1), 1);\n",
  "7\n33\n6\n8\n2\n")
T("fn compose(f, g) { fn h(x) { return f(g(x)); } return h; }\nfn inc(x) { return x + 1; }\nfn dbl(x) { return x * 2; }\nprint compose(inc, dbl)(5);\nprint compose(dbl, inc)(5);\nprint compose(compose(inc, inc), dbl)(1);\n",
  "11\n12\n4\n")
T("fn f() { }\nfn g() { return; }\nfn h(x) { if x == 1 { return 10; } }\nprint f(); print g(); print h(1); print h(2);\nfn k() { return 1; print 99; }\nprint k();\n", "0\n0\n10\n0\n1\n")
T("fn find(xs, t) { let i = 0; while i < len(xs) { if xs[i] == t { return i; } i = i + 1; } return -1; }\nprint find([5, 6, 7], 7); print find([5, 6, 7], 9); print find([], 1);\n", "2\n-1\n-1\n")
T("fn fib(n) { if n < 2 { return n; } return fib(n - 1) + fib(n - 2); }\nprint fib(15); print fib(20);\nfn fact(n) { if n == 0 { return 1; } return n * fact(n - 1); }\nprint fact(30);\n",
  "610\n6765\n265252859812191058636308480000000\n")
T("fn even(n) { if n == 0 { return true; } return odd(n - 1); }\nfn odd(n) { if n == 0 { return false; } return even(n - 1); }\nprint even(100); print odd(100); print even(7);\n", "true\nfalse\nfalse\n")
T("fn d(n) {\n  if n == 0 { return 0; }\n  return 1 + d(n - 1);\n}\nprint d(199);\nfn ack(m, n) { if m == 0 { return n + 1; } if n == 0 { return ack(m - 1, 1); } return ack(m - 1, ack(m, n - 1)); }\nprint ack(2, 3);\n", "199\n9\n")
RT("fn d(n) {\n  if n == 0 { return 0; }\n  return 1 + d(n - 1);\n}\nprint 5;\nprint d(200);\nprint 6;\n", "5\n", 3, "stack overflow")
RT("fn loop() { return loop(); }\nprint 1;\nloop();\n", "1\n", 1, "stack overflow")
T("fn f(a) { return a; }\nprint f(1);\nlet f = 5;\nprint f;\nlet len = 3; print len;\nprint str(len);\n", "1\n5\n3\n3\n")
T("fn p(n) { print n; return n; }\nprint p(1) + p(2);\nprint [p(3), p(4)];\nfn two(a, b) { return a; }\nprint two(p(5), p(6));\nprint p(8) < p(7);\n",
  "1\n2\n3\n3\n4\n[3, 4]\n5\n6\n5\n8\n7\nfalse\n")
# ---- lists and builtins --------------------------------------------------------------------------------------
T('print [1, 2, 3];\nprint [];\nprint [1, "a", [true, "q\\"b\\\\n"]];\nprint ["a\\nb\\tc"];\nprint [1, 2,];\nprint push([1], 2);\nprint [1] + [2, 3];\nprint range(4);\nprint range(0);\n'
  'print len([1, 2, 3]);\nprint [10, 20, 30][1];\nprint "abc"[2];\nprint [[1, 2], [3]][1][0];\nprint [[], [[]]];\nprint ["", " "];\n',
  '[1, 2, 3]\n[]\n[1, "a", [true, "q\\"b\\\\n"]]\n["a\\nb\\tc"]\n[1, 2]\n[1, 2]\n[1, 2, 3]\n[0, 1, 2, 3]\n[]\n3\n20\nc\n3\n[[], [[]]]\n["", " "]\n')
T('print str([1, "a"]);\nprint str("hi");\nprint str(5) + "!";\nprint str(true);\nprint str(len);\nprint len;\nfn foo() { }\nprint foo;\nprint [foo, len];\nprint str(foo);\nprint str(-12);\nprint str([]) + str([[]]);\n',
  '[1, "a"]\nhi\n5!\ntrue\n<builtin len>\n<builtin len>\n<fn foo>\n[<fn foo>, <builtin len>]\n<fn foo>\n-12\n[][[]]\n')
T("let a = [1]; let b = push(a, 2);\nprint a; print b;\nlet c = a + b;\nprint c; print a; print len(c);\nfn grow(xs) { xs = push(xs, 9); return xs; }\nlet d = [1]; let e = grow(d);\nprint d; print e;\n", "[1]\n[1, 2]\n[1, 1, 2]\n[1]\n3\n[1]\n[1, 9]\n")
T('print int("42");\nprint int("-7") + 1;\nprint int("007");\nprint int(5);\nprint int("-0");\nprint int("123456789012345678901234567890") + 1;\nprint substr("hello", 1, 3);\nprint substr("hello", 0, 0) + "|";\nprint substr("hello", 5, 5) + "|";\nprint substr("hello", 0, 5);\n',
  "42\n-6\n7\n5\n0\n123456789012345678901234567891\nel\n|\n|\nhello\n")
T("let xs = range(6); let i = 0; let evens = [];\nwhile i < len(xs) { if xs[i] % 2 == 0 { evens = push(evens, xs[i]); } i = i + 1; }\nprint evens;\n"
  "fn rev(s) { let o = \"\"; let i = len(s) - 1; while i >= 0 { o = o + s[i]; i = i - 1; } return o; }\nprint rev(\"hello\");\nprint rev(\"\");\n", "[0, 2, 4]\nolleh\n\n")
T("fn qs(xs) {\n  if len(xs) < 2 { return xs; }\n  let p = xs[0]; let lo = []; let hi = []; let i = 1;\n  while i < len(xs) { if xs[i] < p { lo = push(lo, xs[i]); } else { hi = push(hi, xs[i]); } i = i + 1; }\n  return qs(lo) + [p] + qs(hi);\n}\nprint qs([5, 3, 8, 1, 9, 2, 7, 3]);\nprint qs([]);\nprint qs([\"b\", \"a\", \"c\"]);\n",
  '[1, 2, 3, 3, 5, 7, 8, 9]\n[]\n["a", "b", "c"]\n')
T("let n = 1; let i = 1; let out = [];\nwhile i <= 15 {\n  if i % 15 == 0 { out = push(out, \"FizzBuzz\"); }\n  else if i % 5 == 0 { out = push(out, \"Buzz\"); }\n  else if i % 3 == 0 { out = push(out, \"Fizz\"); }\n  else { out = push(out, str(i)); }\n  i = i + 1;\n}\nprint out;\n",
  '["1", "2", "Fizz", "4", "Buzz", "Fizz", "7", "8", "Fizz", "Buzz", "11", "Fizz", "13", "14", "FizzBuzz"]\n')
T("fn gcd(a, b) { while b != 0 { let t = a % b; a = b; b = t; } return a; }\nprint gcd(48, 18); print gcd(1071, 462);\nfn collatz(n) { let c = 0; while n != 1 { if n % 2 == 0 { n = n / 2; } else { n = 3 * n + 1; } c = c + 1; } return c; }\nprint collatz(27);\n", "6\n21\n111\n")
T("let n = 30; let sieve = []; let i = 0;\nwhile i <= n { sieve = push(sieve, true); i = i + 1; }\nfn mark(s, k) { let out = []; let j = 0; while j < len(s) { if j > k and j % k == 0 { out = push(out, false); } else { out = push(out, s[j]); } j = j + 1; } return out; }\nlet k = 2;\nwhile k * k <= n { if sieve[k] { sieve = mark(sieve, k); } k = k + 1; }\nlet primes = []; i = 2;\nwhile i <= n { if sieve[i] { primes = push(primes, i); } i = i + 1; }\nprint primes;\n",
  "[2, 3, 5, 7, 11, 13, 17, 19, 23, 29]\n")
T("# comment only\n\n   # another\n", "")
T("", "")
T("print 1; # trailing\nprint 2;#x\n#print 3;\n", "1\n2\n")
T("{ }\n{ { } }\nfn f() { { return 4; } }\nprint f();\n5;\n\"x\";\nlen;\nprint 1;\n", "4\n1\n")
T("if true { print 1; } else { print 2; }\nif false { print 1; } else if true { print 3; } else { print 4; }\nif false { print 5; } else if false { print 6; } else { print 7; }\nif false { print 8; }\nprint 9;\n", "1\n3\n7\n9\n")
T("let i = 0;\nwhile i < 3 { i = i + 1; if i == 2 { print \"two\"; } }\nwhile false { print \"never\"; }\nprint i;\n", "two\n3\n")
# ---- builtin errors ---------------------------------------------------------------------------------------------
for call, msg in [('int("4x")', "invalid argument"), ('int("")', "invalid argument"), ('int("+5")', "invalid argument"), ('int(" 5")', "invalid argument"),
                  ('int("5 ")', "invalid argument"), ('int("-")', "invalid argument"), ('int("1.5")', "invalid argument"), ('int(true)', "type mismatch"),
                  ('int([1])', "type mismatch"), ('int()', "wrong number of arguments"), ('int(1, 2)', "wrong number of arguments"),
                  ('substr("hello", 2, 1)', "invalid argument"), ('substr("hello", -1, 2)', "invalid argument"), ('substr("hello", 0, 6)', "invalid argument"),
                  ('substr(1, 2, 3)', "type mismatch"), ('substr("a", "b", 1)', "type mismatch"), ('substr("a", 0)', "wrong number of arguments"),
                  ('substr(1, 5, 2)', "type mismatch"), ('substr("abc", "x", 99)', "type mismatch"), ('substr("abc", 9)', "wrong number of arguments"),
                  ('range(-1)', "invalid argument"), ('range("a")', "type mismatch"), ('range(1, 2)', "wrong number of arguments"), ('range()', "wrong number of arguments"),
                  ('len(5)', "type mismatch"), ('len()', "wrong number of arguments"), ('len([1], 2)', "wrong number of arguments"), ('len(true)', "type mismatch"),
                  ('push(1, 2)', "type mismatch"), ('push([1])', "wrong number of arguments"), ('push()', "wrong number of arguments"), ('str()', "wrong number of arguments"),
                  ('str(1, 2)', "wrong number of arguments")]:
    RT("print 0;\nprint %s;\n" % call, "0\n", 2, msg)
# ---- runtime errors ----------------------------------------------------------------------------------------------------
for src, msg in [("1 / 0", "division by zero"), ("1 % 0", "division by zero"), ("-5 / (3 - 3)", "division by zero"), ('1 + "a"', "type mismatch"), ('"a" - "b"', "type mismatch"),
                 ('-"a"', "type mismatch"), ("-true", "type mismatch"), ("not 1", "type mismatch"), ('not "x"', "type mismatch"), ("1 and true", "type mismatch"), ("true and 1", "type mismatch"),
                 ("false or 1", "type mismatch"), ("false or true and 1", "type mismatch"), ("0 or true", "type mismatch"), ("[1] < [2]", "type mismatch"), ('1 < "a"', "type mismatch"),
                 ("true < false", "type mismatch"), ("[1][true]", "type mismatch"), ("5[0]", "type mismatch"), ('"abc"["a"]', "type mismatch"), ("[1] + 1", "type mismatch"),
                 ("1 * true", "type mismatch"), ('"a" * 3', "type mismatch"), ('"a" / 0', "type mismatch"), ('true % 0', "type mismatch"), ("1 + true", "type mismatch"),
                 ("[1, 2][2]", "index out of range"), ("[1, 2][-1]", "index out of range"), ('""[0]', "index out of range"), ('"ab"[5]', "index out of range"), ("[][0]", "index out of range"),
                 ("[1][100000000000000000000]", "index out of range"), ("(1)()", "not a function"), ('"a"()', "not a function"), ("[1](0)", "not a function"), ("true(1)", "not a function"),
                 ("5(x)", "undefined variable x"), ("nothing", "undefined variable nothing"), ("len(nothing)", "undefined variable nothing"), ("[1, zz]", "undefined variable zz")]:
    RT("print 0;\nprint %s;\n" % src, "0\n", 2, msg)
RT("fn f(a) { return a; }\nf();\n", "", 2, "wrong number of arguments")
RT("fn f(a) { return a; }\nprint f(1, 2);\n", "", 2, "wrong number of arguments")
RT("fn f(a) { return a; }\nprint f(1, x);\n", "", 2, "undefined variable x")
RT("fn f() { return 1; }\nlet f = f();\nf();\n", "", 3, "not a function")
RT("fn p(n) { print n; return n; }\nprint p(1) / p(0);\n", "1\n0\n", 2, "division by zero")
RT("fn p(n) { print n; return n; }\nprint p(\"a\") / p(0);\n", "a\n0\n", 2, "type mismatch")
RT("fn p(n) { print n; return n; }\nprint p(1) + p(true);\nprint 3;\n", "1\ntrue\n", 2, "type mismatch")
RT("if 1 { print 1; }\n", "", 1, "type mismatch")
RT("print 1;\nwhile \"x\" { print 2; }\n", "1\n", 2, "type mismatch")
RT("let i = 0;\nwhile i < 3 { i = i + 1; }\nif i { }\n", "", 3, "type mismatch")
# line numbers of the triggering token across lines
RT("print 1;\nprint 2 +\n  \"a\";\n", "1\n", 2, "type mismatch")
RT("print [1,\n2]\n[\n5];\n", "", 3, "index out of range")
RT("fn f(a) { return a; }\nprint f\n  (1,\n   2);\n", "", 3, "wrong number of arguments")
RT("if\n  1 { print 1; }\n", "", 1, "type mismatch")
RT("while\n  1 { print 1; }\n", "", 1, "type mismatch")
RT("print\n  not\n  3;\n", "", 2, "type mismatch")
RT("print true\n  and 2;\n", "", 2, "type mismatch")
RT("print\n  -\n  \"a\";\n", "", 2, "type mismatch")
RT("print 1 +\n  nothing\n  + 2;\n", "", 2, "undefined variable nothing")
RT("let a\n  = 1;\na\n  = zz;\n", "", 4, "undefined variable zz")
RT("let a = 1;\nb\n  = 2;\n", "", 2, "assignment to undefined variable b")
RT("print\n  1\n  /\n  0;\n", "", 3, "division by zero")
RT("print len(\n  5\n);\n", "", 1, "type mismatch")
RT("print 1;\n\n\n[1, 2]\n  [\n  7];\n", "1\n", 5, "index out of range")
RT("fn f() {\n  return x;\n}\nprint 1;\nf();\n", "1\n", 2, "undefined variable x")
# ---- syntax errors -----------------------------------------------------------------------------------------------------
for src, line in [
    ("print 1;\nprint 2 +;\n", 2), ("print 1\nprint 2;\n", 2), ("let = 5;\n", 1), ("let x 5;\n", 1), ("let x = ;\n", 1), ("print 1;\nprint 1 < 2 < 3;\n", 2),
    ("print 1 == 2 == 3;\n", 1), ("print 1 < 2 == true;\n", 1), ("return 1;\n", 1), ("print 1;\n{ return; }\n", 2), ("if true {\n print 1;\n", 2), ("if true { print 1; ", 1),
    ('print 1;\nprint "abc;\n', 2), ('print "a\\qb";\n', 1), ('print 1;\nprint "ab\ncd";\n', 2), ("print 3 $ 4;\n", 1), ("print 1;\n@\n", 2), ("let x = 1 & 2;\n", 1),
    ("print (1;\n", 1), ("print ();\n", 1), ("print [1,,2];\n", 1), ("print [,];\n", 1), ("f(1,);\n", 1), ("fn f(a,) { }\n", 1), ("fn (a) { }\n", 1), ("fn f(a, 1) { }\n", 1),
    ("fn 5() { }\n", 1), ("print 1;\nelse { }\n", 2), ("if true { } else print 1;\n", 1), ("x = ;\n", 1), ("1 = 2;\n", 1), ("f(1) = 2;\n", 1), ("let 5 = 1;\n", 1),
    ("print 1;;\n", 1), ("}\n", 1), ("{\n", 1), ("print 1; }\n", 1), ("while true print 1;\n", 1), ("if { }\n", 1), ("let x = 1\n", 1), ("print 1 2;\n", 1), ("print not;\n", 1),
    ("let print = 1;\n", 1), ("let true = 1;\n", 1), ("let and = 2;\n", 1), ("print 12ab;\n", 1), ("print 1 +\n\n", 1), ("print 1;\nx = 1;\nprint ;\n", 3),
    ("fn f() {\n  return 1\n}\n", 3), ("print [1, 2;\n", 1), ("print [1, 2\n", 1), ("print 1 + * 2;\n", 1), ("print a[1;\n", 1), ("print f(1 2);\n", 1),
    ("fn f(a b) { }\n", 1), ("fn f( { }\n", 1), ("fn f()\nprint 1;\n", 2), ("let x = fn;\n", 1), ("print -;\n", 1), ("print 1;\n\n\n  )\n", 4),
    ("if true { print 1; } else { }\nelse { }\n", 2), ("while { }\n", 1), ("print \"unterminated\n", 1), ("\n\n  let y = \"abc\n", 3), ("print 1 ! 2;\n", 1), ("print !true;\n", 1),
    ("print 1 != ;\n", 1), ("print .5;\n", 1), ("print 1.5;\n", 1), ("print 'a';\n", 1), ("print a.b;\n", 1), ("let x = [1, 2]];\n", 1), ("fn f() { fn g( }\n", 1),
    ("print 1;\n#c\nprint (2\n", 3), ("fn f() { return }\n", 1), ("return;\n", 1), ("fn f() { }\nreturn 2;\n", 2)]:
    SE(src, line)
T('print "a\\"b";\nprint "c\\\\";\nprint "\\n" + "x";\n', 'a"b\nc\\\n\nx\n')
T("fn f() { print 1; }\nf();\nfn g(a) { fn h() { return a; } return h; }\nprint g(3)();\n", "1\n3\n")
T("let x = 1;\nfn f() { x = x + 1; }\nf(); f();\nprint x;\n", "3\n")
T("fn counter() { let c = 0; fn up() { c = c + 1; return c; } fn get() { return c; } return [up, get]; }\nlet k = counter(); let up = k[0]; let get = k[1];\nup(); up(); up();\nprint get();\n", "3\n")
# unicode source text and output
T('print "café \U0001F600";\nprint len("café \U0001F600");\nprint ["é"];\nprint substr("日本語", 1, 2);\n', "café \U0001F600\n6\n[\"é\"]\n本\n")
T("print 1;\r\nprint 2;\r\n", "1\n2\n")
T("print 1;\nprint 2;", "1\n2\n")

# ---- run ---------------------------------------------------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="grade-")
try:
    work = os.path.join(tmp, "ws")
    shutil.copytree(ws, work)
    if not os.path.exists(os.path.join(work, "mica.js")):
        print("FAIL: mica.js is missing")
        sys.exit(1)
    os.mkdir(os.path.join(tmp, "adir"))

    def run(i):
        src, out, err, code = cases[i]
        path = os.path.join(tmp, "prog%d.mica" % i)
        with open(path, "wb") as f:
            f.write(src.encode("utf-8"))
        try:
            r = subprocess.run(["node", os.path.join(work, "mica.js"), path], cwd=tmp, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return "case %d timed out: %r" % (i, src[:80])
        so, se = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
        if r.returncode != code or so != out or se != err:
            return "case %d %r: got exit %d stdout %r stderr %r; want exit %d stdout %r stderr %r" % (
                i, src[:100], r.returncode, so[:150], se[:150], code, out[:150], err[:150])
        return None

    def run_cli():
        bad = []
        for args, err in [([], "usage: node mica.js FILE\n"), (["a", "b"], "usage: node mica.js FILE\n"),
                          (["nofile.mica"], "cannot read nofile.mica\n"), (["adir"], "cannot read adir\n")]:
            r = subprocess.run(["node", os.path.join(work, "mica.js")] + args, cwd=tmp, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
            if r.returncode != 2 or r.stdout != b"" or r.stderr.decode() != err:
                bad.append("cli %r: got exit %d stdout %r stderr %r" % (args, r.returncode, r.stdout[:80], r.stderr[:80]))
        return bad

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(run, range(len(cases))))
    results += run_cli()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
bad = [r for r in results if r]
if bad:
    print("FAIL: %d of %d conformance cases failed; first: %s" % (len(bad), len(results), bad[0]))
    for b in bad[1:4]:
        print("  also: " + b)
    sys.exit(1)
print("%d cases" % len(results))
print("PASS")
