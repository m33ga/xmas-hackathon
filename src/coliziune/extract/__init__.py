"""PDF text extraction (WS1, docs/data-pipeline.md).

Column-aware: older Monitorul issues are typeset in two columns, where plain extraction drops or
reorders lines. OCR is a fallback for scans only.
"""
