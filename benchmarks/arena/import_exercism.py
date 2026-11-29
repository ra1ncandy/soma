#!/usr/bin/env python3
"""Turn Exercism practice exercises into arena task packs.

Source: a checkout of https://github.com/Aider-AI/polyglot-benchmark (the harder Exercism practice
exercises; Exercism content is MIT licensed). Each exercise becomes one pack task: the exercise's
instructions as the goal, its stub and tests as the starting workspace, its tests again as the
held-out copy the grader restores, and its example solution as the reference.

Only languages whose tests run offline with what is installed are imported: Python (unittest),
Go (go test) and C++ (the bundled Catch header). Java needs JUnit and AssertJ, JavaScript needs
Jest and Babel, Rust needs a toolchain: none of those is available to an offline contestant, so
those tracks are left out.

Every imported task is checked before it is kept: the grader must fail the stub and pass the
example solution. Exercises that fail the check (for example C++ ones that need Boost) are dropped.

    git clone --depth 1 https://github.com/Aider-AI/polyglot-benchmark.git $ROOT/src
    python3 -I benchmarks/arena/import_exercism.py --src $ROOT/src --out ~/.local/share/soma-arena/packs/exercism

The output is third-party content and is not committed to this repository.
"""
import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LANGS = {
    "python": "python3 -m unittest -q {mods}",
    "go": "go test ./...",
    "cpp": "g++ -std=c++17 -DEXERCISM_RUN_ALL_TESTS -I. {srcs} test/tests-main.cpp -o run_tests && ./run_tests",
}
SKIP_DIRS = {".meta", ".docs", ".approaches", ".articles"}


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def build(lang, ex_dir, out_root):
    slug = os.path.basename(ex_dir)
    conf = json.load(open(os.path.join(ex_dir, ".meta", "config.json"), encoding="utf-8"))["files"]
    solution, tests = conf["solution"], conf["test"]
    examples = conf.get("example") or conf.get("exemplar") or []
    if not solution or not tests or len(examples) < 1:
        return None, "no solution/test/example files listed"
    task_id = "ex-%s-%s" % (lang, slug)
    dst = os.path.join(out_root, lang, task_id)
    shutil.rmtree(dst, ignore_errors=True)
    files = os.path.join(dst, "files")
    for root, dirs, names in os.walk(ex_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for n in names:
            src = os.path.join(root, n)
            rel = os.path.relpath(src, ex_dir)
            os.makedirs(os.path.dirname(os.path.join(files, rel)), exist_ok=True)
            shutil.copyfile(src, os.path.join(files, rel))

    # Held-out pristine tests: the listed test files plus everything else that drives them.
    held = list(tests)
    if lang == "go":
        held += [n for n in os.listdir(ex_dir) if n.endswith("_test.go") and n not in held] + ["go.mod"]
    if lang == "cpp":
        held += ["test/catch.hpp", "test/tests-main.cpp"]
    for rel in held:
        src = os.path.join(ex_dir, rel)
        if not os.path.isfile(src):
            return None, "missing " + rel
        d = os.path.join(dst, "hidden", "tests", rel)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copyfile(src, d)
    with open(os.path.join(dst, "hidden", "grade.json"), "w") as f:
        json.dump({"lang": lang, "solution": solution, "tests": tests}, f, indent=1)

    # Reference: each example file replaces the solution file with the same extension.
    by_ext = {}
    for s in solution:
        by_ext.setdefault(os.path.splitext(s)[1], []).append(s)
    for e in examples:
        targets = by_ext.get(os.path.splitext(e)[1], [])
        if not targets:
            return None, "example %s matches no solution file" % e
        target = targets.pop(0)
        d = os.path.join(dst, "solution", target)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copyfile(os.path.join(ex_dir, e), d)

    shutil.copyfile(os.path.join(HERE, "exercism_grader.py"), os.path.join(dst, "grader.py"))

    docs = os.path.join(ex_dir, ".docs")
    text = "\n\n".join(t for t in (read(os.path.join(docs, n)) for n in ("introduction.md", "instructions.md", "instructions.append.md")) if t)
    if not text:
        return None, "no instructions"
    cmd = LANGS[lang].format(mods=" ".join(t[:-3] for t in tests),
                             srcs=" ".join([s for s in solution if s.endswith(".cpp")] + tests))
    goal = ("Solve this programming exercise by editing %s. The tests are in %s: make all of them pass. "
            "Do not edit the tests; the original test files are put back before your work is checked. "
            "Use only the standard library. Run the tests with: %s\n\n%s") % (
        ", ".join(solution), ", ".join(tests), cmd, text)
    with open(os.path.join(dst, "task.json"), "w", encoding="utf-8") as f:
        json.dump({"id": task_id, "category": "exercism-" + lang, "goal": goal, "max_calls": 30,
                   "source": "exercism/%s/%s" % (lang, slug)}, f, indent=1, ensure_ascii=False)
    return dst, ""


def grade(task_dir, with_solution):
    import tempfile
    ws = tempfile.mkdtemp(prefix="exercism-import-")
    try:
        shutil.copytree(os.path.join(task_dir, "files"), ws, dirs_exist_ok=True)
        if with_solution:
            shutil.copytree(os.path.join(task_dir, "solution"), ws, dirs_exist_ok=True)
        r = subprocess.run([sys.executable, os.path.join(task_dir, "grader.py"), ws], capture_output=True, text=True, timeout=900)
        out = (r.stdout + r.stderr).strip()
        return r.returncode == 0 and out.endswith("PASS"), out[-300:]
    finally:
        shutil.rmtree(ws, ignore_errors=True)


def check(task_dir):
    ok, out = grade(task_dir, False)
    if ok:
        return "the stub passes the tests"
    ok, out = grade(task_dir, True)
    if not ok:
        return "the example solution fails: " + out.replace("\n", " ")[-200:]
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="polyglot-benchmark checkout")
    ap.add_argument("--out", required=True, help="pack directory to write")
    ap.add_argument("--per-lang", default="python=14,go=14,cpp=12",
                    help="how many valid exercises to keep per language, spread evenly over the sorted list (0 = all)")
    args = ap.parse_args()
    want = {k: int(v) for k, v in (kv.split("=") for kv in args.per_lang.split(","))}
    kept_all, dropped = {}, []
    for lang, n in want.items():
        if lang not in LANGS:
            sys.exit("unsupported language %s (supported: %s)" % (lang, ", ".join(LANGS)))
        base = os.path.join(args.src, lang, "exercises", "practice")
        built = []
        for slug in sorted(os.listdir(base)):
            d, why = build(lang, os.path.join(base, slug), args.out)
            if d is None:
                dropped.append((lang, slug, why))
            else:
                built.append(d)
        if lang == "cpp" and built:
            check(built[0])  # builds the shared Catch object once, before the parallel checks
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(check, built))
        valid = []
        for d, why in zip(built, results):
            if why:
                dropped.append((lang, os.path.basename(d), why))
                shutil.rmtree(d)
            else:
                valid.append(d)
        keep = valid if n <= 0 or n >= len(valid) else [valid[i * len(valid) // n] for i in range(n)]
        for d in valid:
            if d not in keep:
                shutil.rmtree(d)
        kept_all[lang] = [os.path.basename(d) for d in keep]
        print("%s: %d exercises, %d valid, kept %d" % (lang, len(built) + sum(1 for x in dropped if x[0] == lang and "ex-" not in x[1]), len(valid), len(keep)))
    for lang, slug, why in dropped:
        print("dropped %s/%s: %s" % (lang, slug, why))
    commit = subprocess.run(["git", "-C", args.src, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    with open(os.path.join(args.out, "MANIFEST.json"), "w") as f:
        json.dump({"source": "https://github.com/Aider-AI/polyglot-benchmark", "commit": commit, "kept": kept_all,
                   "dropped": [{"lang": l, "exercise": s, "reason": w} for l, s, w in dropped]}, f, indent=1)


if __name__ == "__main__":
    main()
