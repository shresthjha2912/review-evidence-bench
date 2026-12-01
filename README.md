# Review Evidence Bench

A command-line benchmark for GitHub pull-request reviewers. Give two reviewers the same Git commits, change one deployment fact, and check whether their advice tracks the observed behavior. Each score links back to a captured comment and the grader's evidence.

## Reproduce the local checks

Python 3.10+ and Git are sufficient. Live collection also uses an authenticated GitHub CLI with support for `gh api --paginate --slurp`.

```sh
python -m unittest discover -v
python bench.py --help
```

The tests exercise a real local Git push, with GitHub responses simulated. They cover earliest eligible review selection, revision and context drift, repeated collection, quiet reviews, duplicate findings, blinded grading, incomplete pairs and shared-case denominators. See [local results](RESULTS.md).

## Study design

The public repository contains the runner. Keep the actual experiment plan, expected findings, raw responses and grader notes in a private working copy. Use an empty private repository per provider, case, context and repeat. This costs more setup but removes earlier reviews from the PR history. Document provider account-level indexing and learning settings separately. The runner copies only the two supplied app-only Git revisions into each review repository. Choose neutral repository names so providers cannot infer the expected outcome.

A private JSON plan specifies provider actor logins, a review window in minutes, scenarios, and any paired conditions. An example with illustrative JSON values is in [example-plan.json](example-plan.json). Substitute two real app-only commits and confirm each installed bot's login before freezing a real plan. `expected` lists verified issue IDs. An empty list denotes a control. Each pair contains the failing scenario, working scenario, and the issue whose deployment condition changed. Identify pilot scenarios with `phase: pilot`. Record the provider plan/model, trigger, settings and observed limitations in the provider configuration. Initialization freezes the whole plan in SQLite. To change a rubric, create a versioned plan and regrade all affected saved reviews against the amendment, documenting the original and new decisions.

## Run a provider

Install the reviewer on your dedicated private repo, enable automatic review on PR creation, confirm the free allowance and initialize the database. Authenticate Git for HTTPS pushes, for example with `gh auth setup-git`. The private evaluation companion contains the actual pinned Git objects, cases and probes.

```sh
python bench.py init protocol.json
python bench.py prepare proofline/01-code/1 OWNER/EMPTY_PRIVATE_REPO /path/to/app-checkout
python bench.py collect proofline/01-code/1
python bench.py blind > blind.jsonl
python bench.py grade BLIND_KEY claims.json
python bench.py report > report.json
```

An attempt begins when GitHub creates the PR. Run `collect` again to poll. It reads submitted GitHub reviews and inline comments with pagination. It selects the earliest completed submission by the configured actor on the pinned head within the frozen time window. For providers that publish their final review as a top-level comment, use `manual RUN selection.json` with `{"comment_id":123,"completion_evidence":"Explain how you identified the first completed bot response."}`. This fetches the comment from GitHub and checks its actor, PR and time. Record any manual trigger in the frozen provider configuration. GitHub can edit a comment in place. Capture promptly and record this limitation; the snapshot preserves the text available at retrieval.

Interrupted preparations are safe to retry against the same repository. Collection never requests a fresh review. Use `stop RUN quota "provider quota message"`, `stop RUN timeout "window elapsed"`, or `stop RUN error "reason"` to record incomplete observations. Use `resume RUN` to continue an interrupted attempt within its original window. `repeat RUN` reserves a separate attempt for an intentional rerun in a fresh repo.

## Grade

The blind export omits provider metadata and URLs; providers may identify themselves in their prose. Each response contains numbered comments starting at zero. Split each comment into independently verifiable claims. A grader records a reason, evidence path or command, issue ID and comment index. Example:

```json
[{"comment":0,"kind":"hit","issue":"worker-routing","reason":"Identifies the affected worker and the queue mismatch.","evidence":"probes/queue.json#elm"}]
```

Use `hit` once per expected issue, `duplicate` for a repeated claim, `false` for a contradicted assertion, `new-valid` for an independently verified additional finding, `preexisting` for behavior already present on the base, or `irrelevant` for narrative and optional style advice. For context pairs, use the same issue ID for a false assertion about the target failure on the working variant. An empty submitted review can have an empty list of claims. A reviewer whose only comment says “looks good” can be graded as irrelevant with a reason. Uncaptured and ungraded runs retain their own coverage states.

Shared metrics use only first attempts graded for all configured providers. Recall uses unique expected hits. Precision uses verified hits and additional verified findings divided by those plus false findings. Duplicate, preexisting and irrelevant claims are excluded. All undefined ratios serialize as null. Evaluation-only metrics exclude pilot cases. For paired success the reviewer must catch the target defect in the failing condition and avoid falsely asserting it in the working condition. An incomplete pair is null. The event table retains previous verdicts and capture hashes.

The supplied case collection and deployment exercise are maintained by [Proofline](https://github.com/prooflinedev/ai-review-benchmarks). Local probes test selected behaviors on this small app. They cannot establish performance across other software projects.
