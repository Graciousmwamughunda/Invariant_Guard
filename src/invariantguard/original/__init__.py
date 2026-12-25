"""Frozen, byte-identical copies of the original InvariantGuard modules.

These files are copied verbatim from git tag ``baseline-original``
(commit bb5af8bdd09fef17845fc930f76088b24340d8f1) and are never edited.
``MANIFEST.sha256`` records their checksums and the checksums of the live
modules they were copied from; ``tests/research/test_original_preserved.py``
fails if either drifts.  The live pipeline still imports the original modules
from their original locations (they are unmodified); the extensions live in
``invariantguard.extensions``.

The copies are not imported by the package (their relative imports refer to
the live modules); they exist for audit and diffing.
"""
