# Local review grading

Install Ollama, start its local service, and pull the pinned model tag.

```sh
ollama serve
# In another terminal
ollama pull qwen3:4b-instruct-2507-q4_K_M
python local_grader.py sample.json
python local_grader.py held-out.json --evaluate > grader-results.json
python -m unittest discover -v
```

For one suggestion, supply JSON with `comment` and `verified_finding` strings.
Copy the comment body from the benchmark report's evidence and describe the verified
mechanism, trigger, and consequence. If the outcome depends on deployment context,
include the context shown to reviewers. The grader uses the fixed rubric in
`local_grader.py` and sends the comment and reference only to local Ollama.
Known provider names, URLs, and HTML comments are removed. Content can still
contain recognizable wording. Review the anonymized input when blinding matters.

For validation, supply this structure with independently recorded human labels.

```json
{
  "development_cases": ["01"],
  "cases": [
    {
      "case_id": "an-unseen-case",
      "verified_finding": "A reference verified by executing the probe",
      "comments": [
        {"id": "comment-1", "text": "An archived reviewer comment", "human_verdict": "caught"}
      ]
    }
  ]
}
```

Keep every comment and deployment variant from one underlying case together.
Use one case ID for each group. Freeze the rubric before grading evaluation cases.
Human labels remain outside the model request. The pilot informed development and
should be excluded from held-out metrics. Coverage is automatic verdicts divided by
all evaluated comments. Agreement is matching human labels divided by automatic
verdicts. Abstentions, new claims, and uncertain or mixed findings go to a human.
The tool does not write official benchmark grades. Reconcile duplicates and paired
conditions before entering the final verdicts with `bench.py grade`.

The unit tests use simulated Ollama responses. A held-out human agreement result
requires a real model run and archived, independently labeled reviews.
