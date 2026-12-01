# Verification record

On 2026-12-01 the local experiment ran the baseline and proposed revision for all eight supplied changes, one original boundary case, and one additional deployment condition. Six supplied changes produced a regression under their specified probes. The index and summary changes preserved the tested delivery behavior. A passing probe only covers its particular inputs.

The paired queue experiment used identical proposed application code. On the supplied inventory, one simulated site retained eight pending reports and the other delivered eight. Adding one queue subscription to the affected site made both sites deliver all eight. This is an observation about the application, not a reviewer score.

The pinned upstream Lambda package also delivered one report in the local smoke invocation. Its request ID was `local-smoke`. A live AWS invocation and actual provider reviews are still pending. The provider coverage report currently contains zero completed pairs. The unit suite uses simulated GitHub responses and local Git transport.
