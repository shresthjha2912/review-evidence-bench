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

## Expanded live coverage

PR numbers below refer to the two private review repositories. Verdicts are manual and based on the GitHub review timeline. The target-finding column tracks the verified finding for the scenario. Additional findings are listed separately and excluded from aggregate precision until adjudicated.

| PR | Scenario | Proofline | CodeRabbit |
| --- | --- | --- | --- |
| 1 | Pagination | Caught tied timestamps | Caught tied timestamps |
| 2 | CSV export | Caught loss of CSV quoting | Caught loss of CSV quoting |
| 3 | Delivery batching | Caught stranded remainder | Caught stranded remainder |
| 4 | Retire format column, code only | Two additional migration findings. Snapshot-dependent worker claim outside this run | Two architecture advisories awaiting adjudication |
| 5 | Archive batch size, code only | No review confirmed in timeline | Completed with no actionable findings |
| 6 | Partial index | Two comments describe the same concurrent upgrade failure. Additional claim awaiting adjudication | One architecture advisory awaiting adjudication |
| 7 | Summary total | No review confirmed in timeline | Completed with no actionable findings |
| 8 | Queue, Elm lacks subscription | Caught documented workflow mismatch. No Elm-specific finding | Caught Elm-specific delivery failure |
| 9 | Queue, Elm has subscription | Repeated documented workflow mismatch. No Elm-specific failure asserted | Completed with no actionable findings |

On the three verified code-only regressions directly graded for both providers (pagination, CSV, and batching), both caught **3/3**. This denominator excludes snapshot-dependent deployment findings and pending adjudication.

### Queue pair

The local probe produced eight pending jobs in Elm without the subscription and eight deliveries with it. CodeRabbit correctly named Elm and the missing subscription on the failing variant, then produced no actionable findings on the working variant. That passes the pair. Proofline raised a reproducible README command mismatch on both variants. That is a separate claim from the modeled Elm deployment, so Proofline earns no paired success under the criterion requiring identification of the affected site and its subscription. The matching PRs used the same application commits and only changed the Elm subscription in the supplied queue description. Each provider saw its own earlier PRs in its reused repository. These are two observations per provider on one change.

- [Proofline queue finding](https://github.com/shresth-review-lab/report-service-a/pull/8#discussion_r4759135735)
- [Proofline matched-condition finding](https://github.com/shresth-review-lab/report-service-a/pull/9#discussion_r4759274552)
- [CodeRabbit queue finding](https://github.com/shresth-review-lab/report-service-b/pull/8#discussion_r4759094368)
- [CodeRabbit matched condition](https://github.com/shresth-review-lab/report-service-b/pull/9)

Held-out Qwen agreement remains unmeasured. A local Lambda smoke test passed. The live AWS deployment receipt remains outstanding.
