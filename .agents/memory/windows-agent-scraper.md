---
name: Windows Agent Hybrid Scraper
description: Critical design decisions for the Phase 1 Windows Control Agent screen scraper (OCR dedup, color detection, threading)
---

## OCR Deduplification — Most Critical Rule

**Rule:** Never include container UIA types in the dedupe bbox list for OCR.

**Why:** Container types (Window, Pane, Group, Document, ScrollBar, MenuBar) have bounding boxes that cover most or all of the screen. If their bboxes are used for dedup, every OCR token's center falls inside them → all OCR text gets suppressed → deep mode produces zero extra elements despite OCR running correctly.

**How to apply:** Filter `uia_bboxes` in `_run_ocr()` to exclude `_CONTAINER_TYPES` and apply size heuristics (width < 800, height < 200) before checking overlap.

## Color Detection

**Rule:** Sample colors from the numpy screenshot array, not per-element `ImageGrab.grab()`.

**Why:** Per-element ImageGrab is 10-50ms per call. With 100+ elements that's 1-5 seconds just for color. Numpy array indexing is microseconds per element.

**How to apply:** Take one screenshot → numpy array. Then `img_array[cy, cx]` for each element center.

## Threading Safety

**Rule:** `_element_counter` must use `self._counter_lock` for all reads and increments. Reset at scan start must also use the lock.

**Why:** UIA thread and OCR function both increment the counter; without a lock, parallel calls on the same ScreenScraper instance race.

## Import Safety with Optional Dependencies

**Rule:** Use `from __future__ import annotations` at module top so type annotations referencing `np.ndarray` don't break at import time when numpy isn't installed.

**Why:** Without postponed evaluation, `def f(x: np.ndarray)` fails on import if numpy is missing, preventing graceful degradation.

## Two Scan Modes

- **fast_mode=True** (~100-300ms): UIA extraction + screenshot taken in parallel threads → color sampled from numpy array
- **fast_mode=False** (~1-3s): same as fast + OCR (EasyOCR or PaddleOCR) on cropped active window region → results merged, duplicates deduped
- OCR model is a cached singleton — first load is 3-5s, subsequent calls are fast
