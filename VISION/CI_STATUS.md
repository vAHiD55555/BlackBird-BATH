# CI status

## Run 12
The first post-hardening CI attempt exposed test/source mismatches:
- The generic policy test still expected the obsolete approval path.
- The Forex policy integration method and complete instrument metadata were not consistently present in the exact tested snapshot.

These were corrected on branch gpt-6:
- Restored the complete Forex-specific policy method.
- Kept the generic method fail-closed without contract metadata.
- Updated the generic policy assertions.
- Updated every Forex policy test to provide explicit contract metadata.

## Required verification
A fresh CI run must pass on both Python 3.10 and 3.12 before this work is considered validated. A previous 31-test run passed before the stricter metadata/tick-size changes; it does not validate the current code.
