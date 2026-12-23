# CI status

## Latest verified run
- Workflow run: 20
- Run ID: 51373232784
- Python 3.10: PASS — 33 tests passed.
- Python 3.12: PASS — 33 tests passed.
- The run checked the latest branch head recorded by PR #1: 734f08f15bed5ef57e8bb2ac87b4f6235d69f4b7.

## Earlier regression and correction
An earlier run exposed stale test expectations and an incomplete tested policy snapshot. The following corrections were committed before the successful run:
- Restored the complete Forex-specific policy method.
- Kept the generic method fail-closed without contract metadata.
- Corrected the generic policy assertions.
- Updated every Forex policy test to supply explicit instrument metadata.

## Remaining verification
The automated suite verifies the implemented calculation and policy boundaries. It does not validate any live market provider, paper-broker fills, margin, financing/swap, gaps, or execution quality. Those components are not implemented yet.
