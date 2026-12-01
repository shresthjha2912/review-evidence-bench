# Verification record

## First live comparison · 1 December 2026

Two real reviewers examined the same pinned pagination change in separate private repositories. Each submitted one actionable finding. Both correctly identified the missing delivery at a page boundary where scheduled times tie.

| Provider | Expected defects caught | False actionable findings | Original review comment (repository access required) |
| --- | ---: | ---: | --- |
| Proofline | 1/1 | 0 | [Finding](https://github.com/shresth-review-lab/report-service-a/pull/1#discussion_r4758945173) |
| CodeRabbit | 1/1 | 0 | [Finding](https://github.com/shresth-review-lab/report-service-b/pull/1#discussion_r4758937771) |

**Verification.** Schedule three reports at the same timestamp and fetch pages of size two. The base revision returns IDs 3, 2, 1 across the pages. The proposed revision returns 3, 2. Its strictly earlier timestamp filter drops ID 1. Both reviewers recommended including the row ID in the cursor and matching the filter to the sort order.

**Protocol.** Both PRs compare base `9b5ac64ab0d3ba414c5edec1e64fcdf8b3b19a1a` with head `b42257746fa78caad922340082a2a27ed00cdeb8`. They used the same title, description and code-only input. Setup workflows lived on a separate branch. Proofline recorded an automatic run. CodeRabbit initially skipped the non-default target branch and received a manual review command. Its status message was excluded from scoring. CodeRabbit labeled its finding as informed by learnings. The grader saw provider identities. This pilot covers one known issue in one public fixture. It establishes no ranking or deployment-context result.

## Local verification

The local experiment exercised all eight supplied changes, one original boundary case, and an additional deployment condition. Six supplied changes regressed under the probes. The index and summary changes passed the tested behaviors.

The same queue patch left eight pending reports at one simulated site and delivered all eight after adding a single queue subscription. The other site delivered all eight in both conditions. This paired experiment still needs live reviewer observations.

The packaged Lambda delivered one report in its local smoke invocation. A live AWS receipt is pending. The runner's ten automated tests passed locally and in GitHub Actions.
