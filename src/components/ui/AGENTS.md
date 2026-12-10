# UI library exports
- Re-export every public UI composition primitive, variant helper, type and provider through src/index.ts, so attached consumers have the same catalogue as the preview.
- The library entry loads src/styles.css as its canonical theme; provider setup guidance stays in .lovable/system.md so consumers retain context boundaries.
