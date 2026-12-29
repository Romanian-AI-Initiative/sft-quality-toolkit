# Contributing

This toolkit is a collaborative candidate contribution to the Romanian AI Initiative. Technical decisions should be discussed openly and supported by reproducible evidence. The same contribution and review expectations apply to everyone, including the initial author.

## Proposed workflow

1. Open or discuss an issue before making substantial changes, especially changes to the schema or validation policy.
2. Develop on a separate branch and include tests for changed behaviour.
3. Run `python -m unittest discover -s tests -v` and the relevant fixture audits.
4. Open a pull request describing the change, test evidence, limitations and any compatibility impact. Seek review from another contributor before merging.

These are proposed collaboration practices, not a claim that repository rules or organization policy have already been configured.

## Data and privacy

Use only explicitly designated artificial software fixtures in the repository and CI. Do not commit real SFT examples, private evaluation data, credentials, personal information or audit outputs on private data. Do not paste these into public issues or external AI tools. Store authorized local inputs and outputs separately and inspect staged changes before committing. The human-authored SFT pilot is separate from software testing.

## Licensing

Software licensing and any contributor agreement are pending organization confirmation. A licence field in a dataset record does not establish legal permission to reuse it. Do not introduce third-party code or data without checking its terms and preserving required attribution. Confirm applicable contribution terms before submitting or distributing code.
