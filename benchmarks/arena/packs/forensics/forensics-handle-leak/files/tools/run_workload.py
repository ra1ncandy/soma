"""python3 tools/run_workload.py INDIR OUTDIR TRACE

Runs the ingest pipeline over INDIR (manifests/ and data/), writes its output under OUTDIR and the
handle trace to TRACE; prints the summary and the handles still open at the end.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from ingest import pipeline, rsrc  # noqa: E402

indir, outdir, trace = sys.argv[1:4]
rsrc.set_trace(trace)
os.environ.setdefault("INGEST_AUDIT", os.path.join(outdir, "audit.log"))
os.makedirs(outdir, exist_ok=True)
print(pipeline.run(indir, outdir))
print("still open: %d" % len(rsrc.open_handles()))
