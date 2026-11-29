# Mica: a tiny scripting language and its interpreter

Build an interpreter for the language Mica as the program `mica.js`, run with Node.js
(`node mica.js FILE`), standard library only, in the root of this directory. FILE is a Mica
source file (UTF-8). The program output goes to standard output, errors to standard error.
Nothing in this task depends on the current time, the environment or standard input.

## Lexical structure

- Whitespace (space, tab, CR, LF) separates tokens. `#` starts a comment that runs to the end of
  the line. Lines are counted from 1 by LF characters.
- Integer literals: one or more ASCII digits (`007` is 7). Integers have unlimited size.
- String literals: `"` ... `"` on one line, with the escapes `\n`, `\t`, `\"` and `\\`. A raw newline,
  any other escape, or a missing closing quote is a lexical error at the line of the opening quote.
- Identifiers: `[A-Za-z_][A-Za-z0-9_]*`. Keywords: `let fn if else while return print true false and or not`.
- Operators and punctuation: `+ - * / % == != < <= > >= = ( ) [ ] { } , ;`. Any other character
  is a lexical error at its line.

## Grammar

```
program   := stmt*
stmt      := 'let' IDENT '=' expr ';'
           | IDENT '=' expr ';'
           | 'print' expr ';'
           | 'if' expr block [ 'else' ( block | ifstmt ) ]
           | 'while' expr block
           | 'fn' IDENT '(' [ IDENT (',' IDENT)* ] ')' block
           | 'return' [ expr ] ';'              (only inside a function body)
           | block
           | expr ';'
block     := '{' stmt* '}'
expr      := orexpr
orexpr    := andexpr ( 'or' andexpr )*
andexpr   := notexpr ( 'and' notexpr )*
notexpr   := 'not' notexpr | cmpexpr
cmpexpr   := addexpr [ ('==' | '!=' | '<' | '<=' | '>' | '>=') addexpr ]     (does not chain)
addexpr   := mulexpr ( ('+' | '-') mulexpr )*
mulexpr   := unary ( ('*' | '/' | '%') unary )*
unary     := '-' unary | postfix
postfix   := primary ( '(' [ expr (',' expr)* ] ')' | '[' expr ']' )*
primary   := INT | STRING | 'true' | 'false' | IDENT | '(' expr ')' | '[' [ expr (',' expr)* [','] ] ']'
```

A statement starting with an identifier followed by `=` is an assignment; otherwise it is an expression
statement. A syntax error is any input that does not match the grammar (including `a < b < c`, a
missing `;`, a `return` outside a function, `let` without a name, or a trailing garbage token).

## Values

Integers, booleans, strings, lists, user functions and built-in functions. Strings are sequences
of Unicode code points. Lists are immutable values: no operation changes a list in place.

## Semantics

- The whole file is parsed first. If there is a lexical or syntax error nothing is executed and
  nothing is printed to standard output.
- A program runs its statements in order in the global scope. `{ ... }` and function bodies open a new
  scope. `let x = e;` evaluates `e` first, then binds `x` in the current scope (rebinding an existing
  name in the same scope is allowed and replaces it). `x = e;` evaluates `e` and then replaces the value
  of the nearest enclosing binding of `x`; if there is none it is a runtime error.
- `fn name(p1, p2) { ... }` binds `name` in the current scope to a function that closes over the scope
  in which the declaration was executed (closures see later changes to the variables they captured).
  Calls bind the parameters in a fresh scope whose parent is the captured scope. A function without
  an executed `return` returns the integer 0; `return;` also returns 0.
- Conditions of `if`, `while`, and the operands of `and`, `or`, `not` must be booleans; there is no
  truthiness. `and` and `or` short-circuit: the right operand is only evaluated when needed, and then
  must be a boolean as well; the result is a boolean.
- `+` works on two integers, two strings (concatenation) or two lists (concatenation into a new list).
  `-`, `*`, `/`, `%` and unary `-` work on integers only. `/` is floor division (rounds toward negative
  infinity) and `%` is the matching modulo (the result has the sign of the divisor, so `-7 / 2` is -4
  and `-7 % 2` is 1, `7 % -2` is -1); a zero divisor is a runtime error.
- `<`, `<=`, `>`, `>=` compare two integers or two strings (by code point order, as in comparing the
  code point sequences); any other combination is a type mismatch.
- `==` and `!=` work on any two values: values of different types are never equal; integers, booleans and
  strings compare by value, lists element by element (deeply), functions only with themselves.
- Indexing `v[i]` works on lists and strings with an integer index; a string index yields a one-character
  string; an index below 0 or at or above the length is a runtime error (no negative indexing).
- Evaluation is left to right (operands, call arguments, list elements). A call evaluates the callee and then all
  its arguments, and only then checks the callee: calling anything that is not a function is a runtime error, and
  so is calling with the wrong number of arguments (checked after the arguments were evaluated).
- The call depth of user functions is limited to 200: the 201st nested active call is a runtime error.

## Built-in functions

They live in the global scope as ordinary bindings (they can be shadowed or reassigned like any variable).

| call | result |
|------|--------|
| `len(x)` | length of a list or string (in code points) |
| `str(x)` | the display form of x as a string (see below; for a string, the string itself) |
| `int(x)` | an integer unchanged; a string made of an optional `-` and digits becomes that integer; any other string is an invalid argument; other types are a type mismatch |
| `push(list, v)` | a new list with v appended |
| `range(n)` | the list `[0, 1, ..., n-1]`; n must be an integer (else type mismatch) and not negative (else invalid argument) |
| `substr(s, i, j)` | the code points of s from index i up to but excluding j; s a string, i and j integers (else type mismatch), `0 <= i <= j <= len(s)` (else invalid argument) |

Built-ins check the argument count first (wrong number of arguments), then the types, then the values.

## Output

`print e;` writes the display form of the value followed by a newline. Display form: integers in
decimal (with a leading `-` if negative); `true` and `false`; a string as itself, unquoted; a list as `[`,
its elements' display forms separated by `, `, `]` where a string element is shown in double quotes with
the characters `\`, `"`, newline and tab written as `\\`, `\"`, `\n`, `\t` (`[]` for the empty list;
nested lists the same way); a user function as `<fn NAME>`; a built-in as `<builtin NAME>`.

## Errors

| situation | stderr (one line) | exit |
|-----------|-------------------|------|
| lexical or syntax error | `syntax error at line L` | 2 |
| runtime error | `runtime error at line L: MESSAGE` | 1 |
| no FILE argument, or more than one | `usage: node mica.js FILE` | 2 |
| FILE cannot be read | `cannot read FILE` (FILE as given) | 2 |

L for a syntax error is the line of the offending token (for a lexical error, see above); when the input
ends too early it is the line of the last token of the file (1 for a file without tokens). MESSAGE is one
of `undefined variable NAME`, `assignment to undefined variable NAME`, `division by zero`,
`type mismatch`, `index out of range`, `not a function`, `wrong number of arguments`,
`invalid argument`, `stack overflow`. L for a runtime error is the line of the token that triggers it:
the operator token for unary and binary operators (`and`, `or`, `not` included), the opening `(` for a
call (this covers the call errors, built-in errors and `stack overflow`), the opening `[` for indexing, the
identifier for an undefined variable or an assignment target, and the `if` or `while` keyword for a non-boolean
condition. Output printed before a runtime error stays printed (standard output is flushed before the
process exits); standard output of a failing run contains nothing else.

## Numbered requirements

1. `node mica.js FILE` runs FILE; no other flags or modes; standard library only.
2. The lexer follows the rules above: comments, escapes, keywords, integers with leading zeros, line counting.
3. Unterminated strings, raw newlines in strings, unknown escapes and stray characters are syntax errors reported with exit 2.
4. The grammar and operator precedence above are exact: `not` binds looser than comparison, comparison is non-associative,
   unary minus binds tighter than `*`, calls and indexing bind tightest and chain (`f(1)(2)[0]`).
5. A trailing comma is allowed in list literals only (not in calls or parameter lists).
6. The whole file is parsed before anything runs; a syntax error prints nothing to standard output.
7. `let` evaluates its expression before binding; blocks and function bodies create scopes; assignment updates the nearest binding.
8. Assignment to an undeclared name and use of an undeclared name are runtime errors with the stated messages.
9. Functions are closures over their defining scope; later changes to captured variables are visible to them.
10. A function that ends without `return` yields 0; `return;` yields 0; `return` outside a function is a syntax error.
11. Recursion works to depth 200; the 201st nested call fails with `stack overflow` at the call's `(`.
12. Conditions and boolean-operator operands must be booleans; `and`/`or` short-circuit and return booleans.
13. `+` on int/int, str/str, list/list; everything else is `type mismatch`; the other arithmetic operators accept integers only.
14. `/` and `%` follow floor semantics for all sign combinations; zero divisors give `division by zero` (after the operands are evaluated and type-checked).
15. Integers are unbounded (`2*2*...` never overflows; factorial of 25 prints exactly).
16. Comparison operators accept two integers or two strings only; strings compare by code points (not by UTF-16 units).
17. `==`/`!=` accept any operands; different types are unequal; lists compare deeply; functions compare by identity.
18. Indexing lists and strings; out-of-range (including negative) is `index out of range`; indexing other types or with a non-integer is `type mismatch`.
19. Calls evaluate the callee, then all arguments left to right, and only then check that the callee is a function (`not a function`)
    and that the argument count matches (`wrong number of arguments`).
20. The built-ins `len`, `str`, `int`, `push`, `range`, `substr` behave as in the table, including their error classes and order of checks.
21. Strings and `len` count Unicode code points (an emoji is one character).
22. `print` uses the display form exactly as specified, including nested lists, quoted and escaped strings inside lists, and function display names.
23. Runtime errors report the line of the specified token, print `runtime error at line L: MESSAGE` to standard error, exit 1, and keep earlier output.
24. Syntax errors report `syntax error at line L` with the line of the offending token (or of the last token at premature end), exit 2.
25. Usage and unreadable-file errors use the stated messages and exit 2.
26. Output text is UTF-8; each `print` ends with one `\n`; nothing else is written to standard output.
27. A program that never terminates is not a valid test; programs may run up to about a million evaluation steps and must finish in a few seconds.
