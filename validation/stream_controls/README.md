# Negative controls from the collector

This cohort contains 64 primary Form 8-K documents filed on December 4, 2026. The selection includes amendments where applicable. The originals came from the running collector, which recorded their unmodified bytes, SEC acceptance times, and local receipt times.

We selected primary documents with a clear non-earnings subject, no listed EX-99 attachment, and no numeric consolidated revenue forecast. We screened by subject and revenue or sales terminology, reviewed each disclosed event, sorted by accession, and froze the labels. The filings cover votes, financing, personnel changes, listing rules, and share transactions. `gold.json` contains the supporting evidence. `sources.json` contains the document URLs and checksums.

These files test for false positives in straightforward negative examples. They cannot establish the false-positive rate across the SEC feed. The other two held-out cohorts include earnings releases with more difficult quarterly and segment-level guidance.
