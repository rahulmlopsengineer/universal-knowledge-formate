# UKF reader release and versioning

The format version and reader SDK version are independent. A reader release documents the UKF versions it supports; a UKF writer must not silently change the meaning of an existing field. Compatibility-breaking archive changes require a new format version and a migration path.

The Python and TypeScript readers currently use SDK version `0.1.0` and declare format support for UKF `0.2.0-draft` and `0.3.0`. They are local source packages and have not been published to PyPI or npm. Use `python -m build` / `pip install ./ukf-reader` and `npm pack` from the respective package folders for local artifacts. Do not publish until license, CI, fixture compatibility, release metadata and package provenance are reviewed.
