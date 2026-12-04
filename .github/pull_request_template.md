## Summary

Closes #

## Type

- [ ] Protocol (before freeze) / deviation (after freeze)
- [ ] Corpus
- [ ] Bench code
- [ ] Results (run)
- [ ] Analysis / docs / CI

## Traceability

- Milestone:
- Protocol version (`protocol-v0.1` or `protocol-v1.0`):
- Run ID(s), if results are added:
- Hypotheses or metrics affected:

## Method checklist

- [ ] After the freeze, any change to protocol, thresholds or classification rules is logged in `protocol/DEVIATIONS.md`
- [ ] Pilot artefacts are labelled PILOT and stay out of `analysis/`
- [ ] Every figure in a claim comes with its 95% CI and n
- [ ] No claim about a vendor product (Purview, Symantec) and no ranking of models in the main text
- [ ] Tables touched by this PR regenerate from raw outputs with one command

## Security checklist (mandatory)

- [ ] No real personal, customer, employee or banking data
- [ ] No secret, token, password or connection string
- [ ] No client or employer name
- [ ] No adversarial prompt, evasion recipe or list of phrasings that defeat detection
- [ ] Regulatory statements cite the text and are marked TO VERIFY if not checked against the official source
