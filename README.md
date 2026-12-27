# win-duplicate-content-finder

Find files with identical contents under a directory. Same-size candidates are hashed with SHA-256, then byte-compared before a duplicate group is reported. Symlinks and Windows reparse points such as directory junctions are skipped and never followed; a reparse point cannot be used as the scan root. Nothing is deleted, renamed, or changed.

```powershell
py .\win_duplicate_content_finder.py C:\data\downloads
py .\win_duplicate_content_finder.py C:\data\downloads --format json
```

The report includes duplicate paths, byte size, SHA-256 and an estimate of potentially reclaimable bytes. Hard-linked paths count as duplicates, but contribute zero reclaimable bytes when they refer to the same file identity. The estimate is informational; it does not account for compression, sparse files, filesystem allocation units, or concurrent changes elsewhere in the tree. Read and permission failures are listed and make the scan incomplete (exit code `1`). Invalid directory: exit code `2`; complete scan: `0`.

Requires Python 3.10 or newer. Uses only the standard library.

Test with:

```powershell
py -m unittest discover -s tests -v
```

MIT License. See [LICENSE](LICENSE).
