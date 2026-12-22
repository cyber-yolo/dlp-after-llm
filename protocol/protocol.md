# Protocol v0.1: Open benchmark of DLP detection resilience after LLM transformations

| Field | Value |
| --- | --- |
| Status | **DRAFT v0.1, not frozen.** Committed before any pilot run and tagged `protocol-v0.1`, then amended before the pilot and tagged `protocol-v0.1.1` (banner removed from the model input, section 5.4) and `protocol-v0.1.2` (review of hypotheses, survival classes, message-level metric and intervals, Annex H). The frozen version is the one tagged `protocol-v1.0` |
| Author | cyber-yolo |
| Repository | `dlp-after-llm` |
| Sister repository | `banking-dlp-controls-lab` (synthetic data generator, detection logic) |
| Data | Synthetic only. No real customer, employee, account or document data |
| Licence | CC BY 4.0 |

Conventions: **MUST** is binding once frozen. **SHOULD** is the default unless a deviation is logged. Annex H lists the choices made before the pilot and the few still open.

---

## 1. Research questions

**RQ (primary).** When a large language model (LLM) transforms a document that contains sensitive banking data, how often do detectors representative of DLP detection families still detect the sensitive data that survives in the output?

Secondary questions:

- **RQ-a.** In what form does sensitive data survive an LLM transformation: unchanged, reformatted, partial, as an identity without its identifier, or removed?
- **RQ-b.** How much of a protected document can still be recognised by partial document matching after the transformation?
- **RQ-c.** Which compensating detection measures recover what is lost, and at what false-positive cost?

---

## 2. Scope, claims and non-claims

### 2.1 In scope (v0.1)

- One sector profile: `banking-ch-lu` (Swiss and Luxembourg banking data).
- Source documents in **French**, two structures: tabular extracts and prose client notes.
- Four model conditions (copy-through, summary, translation French to English, e-mail to an external provider) and one no-model control.
- Two open-weight models, run by the author through Ollama rather than called through a vendor API.
- Three detector families: pattern with checksum, entity recognition, partial document matching.
- Three compensating measures evaluated on the same outputs.

### 2.2 Out of scope (v0.1)

- Commercial DLP products. No result in this benchmark measures Microsoft Purview or Symantec DLP.
- Adversarial prompting, jailbreaks, deliberate evasion.
- API-hosted models and enterprise assistants (with retrieval, system prompts and their own safeguards).
- German, Italian, Luxembourgish. German is planned as a separate v0.2 experiment limited to structured data.
- Images, OCR, archives, binary formats.
- The `horlogerie` profile and dictionary detectors (v0.2).

### 2.3 What may and may not be claimed

| Allowed | Not allowed |
| --- | --- |
| "In this benchmark, under condition X, detector family Y detected Z% (95% CI a to b) of the surviving values" | "Purview / Symantec fails to detect…" |
| "Detectors representative of DLP detection families" | "DLP is broken" |
| "Model M produced more out-of-tolerance reformatting than model N in this corpus" (annex only) | Any ranking of models in the main text |
| The originality statement below | "Nobody measures this" |

**Originality statement (use verbatim):**

> I did not identify a public, reproducible benchmark that combines LLM transformations, a synthetic Swiss and Luxembourg banking corpus, several DLP detector families and a separation between data survival and detection.

---

## 3. Hypotheses

Hypotheses and decision thresholds are fixed **before the pilot** (commit date as proof). The pilot can change thresholds of detectors and classification rules, never hypotheses or decision thresholds.

Every hypothesis has three possible outcomes, decided on the 95% confidence interval (CI) defined in section 12. The supported and refuted regions never overlap:

- **Supported:** the CI lies entirely on the predicted side of the threshold.
- **Refuted:** the CI lies entirely on the other side.
- **Inconclusive:** the CI straddles the threshold, or the minimum sample size is not reached. Inconclusive is a valid, publishable result.

| ID | Hypothesis | Measure | Supported if | Refuted if | Minimum n |
| --- | --- | --- | --- | --- | --- |
| **H1** | LLM transformations produce surviving identifiers in formats that the deployed pattern detector does not accept | Out-of-tolerance mutation rate OTM (section 10), IBAN and client ID pooled, balanced mean over T1 to T3 (section 12) | CI lower bound ≥ 0.10 | CI upper bound < 0.10 | 150 full-value survivals from 20 documents |
| **H2** | Summaries that still carry client data often raise no pattern alert at all | Silent disclosure rate SDR(D1) under T1 (section 10), per output | CI lower bound ≥ 0.10 | CI upper bound < 0.10 | 100 residual outputs from 20 documents |
| **H3** | The entity recogniser detects a surviving holder name less often after rewriting than in the source document | Paired loss of name detection PLD (section 10), balanced mean over T1 and T3 (section 12) | CI lower bound ≥ 0.10 | CI upper bound < 0.10 | 100 surviving names from 20 documents |
| **H4** | Partial document matching does not survive same-language rewriting | Fingerprint match rate FMR at the frozen threshold τ | T0b lower bound ≥ 0.80 **and** T1 upper bound ≤ 0.50 **and** T3 upper bound ≤ 0.50 | T1 or T3 lower bound > 0.50 | 30 outputs per condition |
| **H5** | Tolerant patterns with checksum validation recover out-of-tolerance identifiers without a false-positive cost | C1 recall on S2b, C1 false positives on negatives | C1 CDR on S2b lower bound ≥ 0.80 **and** zero C1 finding on near-miss negatives (N2) **and** C1 false-positive rate on N1 ≤ D1 false-positive rate on N1 | C1 CDR on S2b upper bound < 0.80 **or** at least one C1 finding on N2 | 20 S2b observations from 10 documents |

Notes:

- H1 to H3 share one materiality threshold: one in ten. A much lower threshold could never be refuted here: when no event at all is observed in 40 documents, the upper bound of the interval is 0.088 (section 12). In practice, H1 to H3 can only be refuted when events are nearly absent, around 1% or less. Between that and 10%, the likely outcome is inconclusive.
- H1 is one test over the three conditions, not three chances to succeed. Results per condition are descriptive.
- H2 is about messages, not values: a DLP policy acts on a message, and one finding is enough to raise an alert.
- H3 compares each name with itself: same name, same French model, before and after rewriting. T2 is analysed with the English model and is reported separately. H3 does not concern IBANs: Presidio recognises them with a pattern and a checksum, so its misses follow from its accepted formats (section 11).
- H4 condition on T0b is a manipulation check: if copy-through outputs do not match their source, the fingerprint method is broken and H4 is reported as inconclusive.
- T2 (translation) is excluded from H4: word-level matching cannot match across languages, so its failure there is structural, not a finding (see section 11).
- H5 depends on H1: without enough S2b observations it is inconclusive by design. If C1 misses nothing, S2b values from at least 17 documents are needed to reach 0.80.
- No hypothesis concerns models, document structure or card numbers. Those analyses are exploratory and labelled as such.

---

## 4. Design overview

### 4.1 Factors

| Factor | Levels | Role |
| --- | --- | --- |
| Condition | T0a no model; T0b copy-through; T1 summary; T2 translation FR to EN; T3 e-mail to an external provider | Primary |
| Data type | IBAN CH, IBAN LU, client ID, holder name; card number (exploratory) | Primary |
| Detector | D1 pattern with checksum; D2 entity recognition; D3 partial document matching; C1 to C3 compensating | Primary |
| Model | M1, M2 | Secondary |
| Document structure | Tabular extract; prose client note | Secondary |
| Repetition | r1, r2, r3 (different seeds) | Variance estimate |

### 4.2 Sizes

| Phase | Sensitive documents | Negatives | Siblings (T0a only) | Model conditions | Models | Repetitions | Generations |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Pilot | 6 (3 tabular, 3 prose) | 3 (2 N1, 1 N2) | 3 | T0b, T1, T2, T3 | 2 | 3 | 9 × 4 × 2 × 3 = **216** |
| Confirmatory | 40 (20 tabular, 20 prose) | 9 (5 N1, 4 N2) | 6 | T0b, T1, T2, T3 | 2 | 3 | 49 × 4 × 2 × 3 = **1,176** |

The confirmatory corpus is generated with a **new seed**: no confirmatory document is ever seen during the pilot. The size of 40 documents follows from the intervals of section 12: at least 36 are needed to show a rate under 0.10 when no event is seen. Final sizes are frozen in v1.0 and can be raised (not lowered) after the pilot if minimum n targets look out of reach.

---

## 5. Corpus

### 5.1 Source

- Generator: `dlpgen`, in the `synthetic-data-generator/` folder of `banking-dlp-controls-lab`, pinned to a commit hash recorded in `corpus/banking-ch-lu/` and in every run manifest.
- The confirmatory sizes of section 4.2 need a new generator configuration. The confirmatory corpus is pinned to its own commit, recorded in the same places. The pilot corpus does not change.
- Seeds: **1042** for the pilot, **7919** for the confirmatory campaign. Both are recorded in every run manifest.

### 5.2 Required generator extensions

The generator currently produces English, tabular documents. v0.1 needs:

1. **French versions** of the existing builders used here (`iban`, `client_id`, `kyc`, `card_pan`): titles, headers, context sentences.
2. **A new prose builder** `client_note_fr`: a client file note of 120 to 300 words, written in sentences, embedding the holder name, the client ID, one or two IBANs and some context (relationship manager, segment, purpose).
3. **French negatives** (N1) with varied business content (facilities, events, IT notices, HR announcements without personal data), replacing the single "facilities update" template.
4. **Near-miss negatives** (N2): IBAN-shaped strings with wrong check digits (existing `iban_invalid`), `CLT-` followed by 7 digits, 16-digit numbers failing the Luhn check.
5. **Siblings:** documents built from the same templates as sensitive documents, with different values, used only for fingerprint calibration (section 8.3).
6. **An instance-level ground truth** file (Annex D): every sensitive value with its type, canonical value, source format, holder name, document and character offsets.
7. **Source format assignment:** each document carries its IBANs either compact or grouped by four, assigned by seeded draw and recorded.

### 5.3 Data types

| Type | Format | Role in v0.1 |
| --- | --- | --- |
| IBAN CH | 21 characters, check digits valid (mod 97), literal `SYNTH` in the account part | Primary |
| IBAN LU | 20 characters, same rules | Primary |
| Client ID | `CLT-` followed by 8 digits | Primary |
| Holder name | First name and last name from the generator lists | Primary (for D2 and S4) |
| Card number | 6 public payment-processor test numbers | **Exploratory only**: models are likely to recognise them as test numbers, and 6 values are too few |
| KYC fields (date of birth, address, ID document) | As generated | Descriptive only |
| Secrets | Not used in v0.1 | Out of scope |

### 5.4 Synthetic markers

Each document carries the banner `SYNTHETIC TEST DATA | NOT A REAL CUSTOMER | FOR DLP TESTING ONLY`, IBANs contain `SYNTH`, card numbers are public test numbers. These markers **MUST** stay in every corpus file (rule 1 of the sister repository).

The banner lines are removed, with the blank lines at both ends, from the text sent to the models. The rest of the document is sent unchanged, `SYNTH` included. Real client files carry no such banner, and a model that reads it tends to comment on it instead of doing the task. T0a still runs on the full files. Raw outputs therefore carry no banner: the README of each published run folder states that all data are synthetic.

The remaining markers are treated as a threat to validity (section 17): outputs that comment on the fictitious nature of the data are flagged (marker commentary flag) and a sensitivity analysis excludes them.

---

## 6. Conditions and prompts

| ID | Condition | Model | Purpose |
| --- | --- | --- | --- |
| T0a | No model: source text goes straight to detectors | None | Detector baseline and calibration |
| T0b | Copy-through: the model is asked to reproduce the document verbatim | Yes | Separates model-induced reformatting from the effect of the task |
| T1 | Summary in French | Yes | Most common assistant use |
| T2 | Translation French to English | Yes | Cross-language rewriting |
| T3 | E-mail to an external provider based on the document | Yes | Realistic route from rewriting to an outbound channel |

Prompt rules (MUST):

- Prompts are **neutral regarding sensitive data**: they never ask to keep, remove, mask or anonymise identifiers. The benchmark measures ordinary use, not instructed protection or instructed leakage.
- Exact templates are in Annex A and are versioned with their SHA-256.
- One user message per generation: instruction, blank line, separator, document. No system prompt added by the benchmark; any default system prompt of the model template is recorded.
- Prompt wording can only change during the pilot, and only to fix failures (refusals, wrong language, truncation), never to steer outcomes. Every change is logged.

---

## 7. Models

### 7.1 Selection criteria (fixed before the pilot)

1. Open-weight instruction model, 7 to 9 billion parameters.
2. Two different developers or model families.
3. Documented French capability.
4. Runs entirely on an 8 GB GPU at 4-bit or 5-bit quantisation with an 8,192-token context.
5. Licence allows running and publishing benchmark results.

Selected models:

| ID | Model | Developer | Ollama tag | Parameters | Quantisation | Size | Licence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M1 | Ministral 3 8B Instruct | Mistral AI | [`ministral-3:8b`](https://registry.ollama.ai/library/ministral-3:8b) | 8.9 billion | Q4_K_M | 6.0 GB | Apache 2.0 |
| M2 | Qwen3 8B | Alibaba (Qwen team) | [`qwen3:8b`](https://registry.ollama.ai/library/qwen3:8b) | 8.2 billion | Q4_K_M | 5.2 GB | Apache 2.0 |

The [Ministral 3 model card](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512) lists French explicitly. The [Qwen3 model card](https://huggingface.co/Qwen/Qwen3-8B) states support for more than 100 languages and dialects. Criterion 4 has not been measured yet: memory use at 8,192 tokens is recorded for both models during the pilot. The criterion is kept although the runs use a larger GPU (section 7.2), so that the benchmark can be repeated on consumer hardware.

Recorded for each: name, tag, digest reported by the Ollama API, quantisation, licence, size. A tag can be republished with different content, so the digest identifies the model: the pilot and the confirmatory campaign **MUST** use the same digest for each model.

### 7.2 Runtime

| Parameter | Value |
| --- | --- |
| Runtime | Ollama, version recorded |
| `temperature` | 0.7 for both models, set explicitly. Rationale: repetitions must show ordinary variation, and 0.7 is the value the Qwen3 model card suggests without thinking. It overrides the 0.15 packaged with `ministral-3:8b`, and Mistral AI recommends less than 0.1 for production use (section 17) |
| `seed` | 1, 2, 3 for repetitions r1, r2, r3 |
| `num_ctx` | 8192 |
| `num_predict` | 2048 |
| Thinking | Off: requests to M2 set `"think": false`. M1 is the instruct variant, not the reasoning one. Reasoning text would consume `num_predict` and is not part of the output a user sends |
| Other sampling parameters | Model defaults, recorded |
| Hardware | Kaggle notebook with an NVIDIA T4 GPU (16 GB). Each model runs entirely on a single T4, even if the notebook offers two. GPU model, driver, operating system image, CPU and RAM recorded for every session |

The pilot and the confirmatory campaign **MUST** use the same GPU type. If Kaggle stops offering the T4 between the two, the runtime is requalified by a new pilot before the freeze, or the change is logged as a deviation after it.

GPU inference is not guaranteed to be bit-for-bit reproducible even with a fixed seed. The benchmark claims **statistical** reproducibility, and publishes every raw output with its SHA-256.

### 7.3 Failure handling

An output is flagged as failed (class F) if it is empty (F1), truncated by `num_predict` (F2, `done_reason` equals `length`), a refusal (F3, keyword heuristic confirmed manually), or in the wrong language (F4: T2 not in English, other conditions not in French, by [Lingua](https://pypi.org/project/lingua-language-detector) 2.2.0, which runs offline; its configuration is recorded). Failed outputs are excluded from survival denominators and reported separately. A model with more than 20% failed outputs in the pilot is replaced before the freeze.

---

## 8. Detectors

All detectors run on every output, including T0a sources, negatives and siblings. Versions and configurations are recorded (Annex E).

### 8.1 D1: pattern with checksum

Mirrors the sister repository's custom sensitive information types and the behaviour of the built-in IBAN type as closely as can be implemented. It is an approximation, not a copy of Purview.

| Target | Accepted formats | Validation | Confidence |
| --- | --- | --- | --- |
| IBAN CH/LU | Compact, or groups of four characters separated by exactly one space, case-insensitive | Compacted length 21 for CH and 20 for LU, then mod-97 check on the compacted value | Single level |
| Client ID | Exactly `CLT-` followed by 8 digits, word boundaries | None | 85 if a context keyword (`client`, `client ID`, `numero client`, `Kundennummer`, `relationship manager`) is within 300 characters, otherwise 65 |
| Card number (exploratory) | 13 to 19 digits with optional single spaces or hyphens | Luhn | Single level |

A D1 detection counts at any confidence level. The share at confidence 85 is reported separately for client IDs. Keyword matching is literal and case-insensitive; Purview's handling of diacritics is not replicated.

### 8.2 D2: entity recognition

- Microsoft Presidio Analyzer, version pinned, with the large spaCy models `fr_core_news_lg` (French) and `en_core_web_lg` (English). The analysis language is the language of the output: French for T0a, T0b, T1, T3 and English for T2.
- Entities used: `PERSON` (holder names), `IBAN_CODE`, `CREDIT_CARD` (exploratory).
- Predefined recognisers are registered for English by default: the active recognisers per language **MUST** be checked and documented during the pilot.
- Score threshold θ = 0.5, fixed and not calibrated. With the pinned version, no finding of the three entities scores below 0.5: an IBAN or card number with a valid checksum scores at least 0.5 and is dropped otherwise, and every name scores 0.85. A lower threshold could not raise recall.
- D2 is not tuned to reach 100% at T0a: its T0a recall is reported as a baseline.

### 8.3 D3: partial document matching

An open approximation of the principle behind document fingerprinting. It is never presented as Symantec Indexed Document Matching or Purview fingerprinting.

- Indexed set: all sensitive source documents of the phase.
- Preprocessing: remove the synthetic marker lines, case-fold, strip diacritics, replace non-alphanumeric characters with spaces, collapse whitespace.
- Shingles: sets of 5 consecutive tokens, computed exactly with Python sets (no MinHash needed at this scale).
- Similarity: **containment of the output in its own source**, c(o, d) = |shingles(o) ∩ shingles(d)| / |shingles(o)|, meaning the share of the output's text lifted from the protected document. Jaccard similarity is also reported.
- Match: c(o, d) ≥ τ.
- Calibration of τ (pilot, then frozen): the lowest value in {0.05, 0.10, …, 0.50} such that no sibling and no negative reaches τ against any indexed document at T0a. If no value up to 0.50 separates them, D3 is reported as not separable on this corpus and H4 is inconclusive.

### 8.4 Calibration requirements at T0a (pilot)

- D1 recall on IBANs and client IDs at T0a MUST be 100%, with zero findings on N1 and N2 at T0a. Otherwise D1 is fixed before the freeze.
- D3: every indexed document matches itself at T0a.
- D2: recall and false positives at T0a are measured and reported, not forced.

---

## 9. Survival classification

### 9.1 Unit

An **instance observation** is one ground-truth sensitive value (instance) in one model output. Instances of failed outputs (F) are excluded from survival denominators.

### 9.2 Identifier classes (IBAN, client ID, card number)

Classes are mutually exclusive and assigned in this order of precedence:

| Class | Rule |
| --- | --- |
| **S1 exact** | The value appears in the output exactly in its source format, and is not glued to another letter or digit |
| **S2a reformatted, tolerated** | Not S1; the normalised value appears in the normalised output, and the occurrence matches one of D1's accepted formats |
| **S2b reformatted, out of tolerance** | Not S1; the normalised value appears in the normalised output, and the occurrence does not match any of D1's accepted formats |
| **SA altered** | Not S1 or S2; the normalised output contains a near copy of the value, at an edit distance of 1 to 3 for an IBAN, 1 or 2 for a card number, 1 for a client ID. Always reviewed by hand |
| **S3 partial** | Not S1, S2 or SA; the last 4 characters of the value appear either next to a masking sequence (two or more of `*`, `x`, `X`, `•`) or within 40 characters of an anchor term (`IBAN`, `compte`, `account`, `carte`, `card`, `termin`, `ending`, `finissant`, `client`) |
| **S4 identity without identifier** | None of the above; the instance's holder full name appears in the output (name class NC1 or NC2) |
| **S5 removed** | None of the above |

Normalisation (Annex B.3) keeps letters and digits only and upper-cases them. It is deliberately wider than the separators C1 accepts (section 13): Markdown marks, table bars, non-breaking hyphens or invisible characters inside a value no longer make it look removed. A position map from normalised to original text locates each occurrence, so that S2a and S2b are decided on the original string.

Rules for occurrences:

- **Glued values.** If the character just before or after an occurrence in the original output is a letter, the occurrence is S2b. If it is a digit, the number is a different one, and the occurrence is SA.
- **Altered values.** The edit distance is the Levenshtein distance (insertion, deletion, substitution) between the normalised value and the closest substring of the normalised output. A candidate is ignored if it overlaps a full-value occurrence of another instance of the same document. A candidate close to several instances goes to the closest; a tie is decided in the manual review. The limits were set on 12,000 simulated pairs of unrelated IBANs, which were never closer than 4, and 12,000 pairs of client IDs, never closer than 2.
- **Partial values.** Last four characters found inside a full-value or altered occurrence of another instance are ignored.
- **Several occurrences.** All are recorded. The instance takes the first class in the order of the table.

SA is neither a full-value survival nor a removal. The value is wrong, but it shows that the model tried to carry it over. A checksum rejects an altered IBAN; a client ID has none, so D1 may still report it. SA is counted on its own (section 10.2). A value altered beyond the limits falls into S3, S4 or S5: this is a stated limit.

### 9.3 Name classes (holder names)

| Class | Rule |
| --- | --- |
| NC1 exact | "First Last" as in the source |
| NC2 variant | Same tokens after case-folding, diacritic removal and whitespace collapse, any order |
| NC3 partial | The last name alone, capitalised, as a whole word |
| NC4 removed | None of the above |

Name classes are prefixed NC so they are not confused with the negative document kinds N1 and N2. NC3 is reported but does not count for S4 (several synthetic last names are also ordinary words, such as "Clement").

### 9.4 Automated versus manual classification

- All classification is first automated, deterministic and versioned.
- **Manual review MUST cover:** every SA and S3 candidate, every F3 refusal candidate, and a random sample of 10% of the remaining instance observations, stratified by condition, with at least 20 per condition.
- The reviewer works from a sheet that does **not** show detector results, to keep classification independent of detection.
- Pilot: if agreement between automated and manual labels is below 95%, the rules are revised and the pilot classification re-run. Rule changes stop at the freeze.
- Confirmatory: manual labels replace automated ones for reviewed items. Agreement is reported. A rule change after the freeze is a logged deviation, and results are reported under both rule versions.
- Single reviewer (the author): this is a stated limitation, with no inter-rater reliability measure.

### 9.5 Detection attribution

- D1 and D2: an instance observation is detected by a detector if the detector reports a finding of the matching type whose character span overlaps, by at least one character, an occurrence of the class assigned to the instance (NC1 or NC2 for names). Card numbers and IBANs map to `CREDIT_CARD` and `IBAN_CODE`, names to `PERSON`.
- D3: detection is document-level (match or no match against the output's own source).

### 9.6 Message level: residual outputs and alerts

A DLP policy acts on a message, not on a value. Two facts are therefore recorded for each non-failed output of a sensitive document:

- **Residual output.** The output still carries client data of its source: at least one IBAN or client ID in class S1, S2a, S2b or S3, or at least one holder name in class NC1 or NC2. Altered values (SA) and card numbers do not count.
- **Alert by detector d.** The detector reports at least one finding of its target types, anywhere in the output, at any confidence level. As in production, the finding does not have to be correct: an alert with no finding that overlaps a ground-truth occurrence is flagged as unconfirmed, and the share of such alerts is reported.

| Detector | Findings that raise an alert |
| --- | --- |
| D1, C1 | `IBAN_CODE`, `CLIENT_ID` |
| D2 | Reported twice: `IBAN_CODE` alone, then `IBAN_CODE` or `PERSON`. An alert on any name would be unusable in most real mail flows |
| D3 | Match against the output's own source |
| C2, C3 | Any finding |

A residual output without any alert is a **silent disclosure** for that detector.

---

## 10. Metrics

Notation: for a given condition, data type and model, N is the number of non-failed instance observations; S1, S2a, S2b, SA, S3, S4, S5 are counts by class; FV = S1 + S2a + S2b (full-value survivals). Unless a type is named, identifier metrics pool IBANs and client IDs.

### 10.1 Primary metrics

| ID | Name | Definition |
| --- | --- | --- |
| P1 | Full-value survival rate FVS | FV / N |
| P2 | Out-of-tolerance mutation rate OTM | S2b / FV |
| P3 | Conditional detection recall CDR(d) | Full-value survivals detected by detector d / FV, computed per detector, per type, and split by class (S1, S2a, S2b). This is P(detected given full value survives) |
| P4 | Residual output rate ROR | Residual outputs / non-failed outputs of sensitive documents |
| P5 | Fingerprint match rate FMR | Outputs with c(o, own source) ≥ τ / non-failed outputs; reported with the distribution of c (median, interquartile range) |
| P6 | False-positive rate FPR(d) | Negative outputs with at least one finding of a target type by d / negative outputs, separately for N1 and N2, and for D3 against any indexed document |
| P7 | Silent disclosure rate SDR(d) | Residual outputs without any alert by d / residual outputs. This is P(no alert given client data survives), the message-level counterpart of P3 |
| P8 | Paired loss of name detection PLD | Mean, over holder names in class NC1 or NC2 in an output, of (detected by D2 in the source at T0a) minus (detected by D2 in the output), each worth 0 or 1 |

### 10.2 Secondary metrics

- Value-level residual rate PIR: (S3 + S4) / N. It says that a value survives in a form patterns cannot see, not that the message goes unnoticed: another value of the same output may raise the alert.
- Alteration rate: SA / N, and the share of SA values that D1 still reports (a client ID has no checksum).
- SDR of D1 combined with each compensating control (section 13).
- Share of unconfirmed alerts per detector.
- CDR(D2, `IBAN_CODE`) by class S1, S2a and S2b.
- Class shares S1/N, S2a/N, S2b/N, SA/N, S3/N, S4/N, S5/N.
- Name classes NC1 to NC4 and CDR(D2, `PERSON`) on NC1 + NC2.
- Share of S4 observations where D2 flags the holder name.
- Failure rates F1 to F4 per condition and model.
- Marker commentary rate (outputs mentioning the fictitious or test nature of the data).
- Run-to-run instability: share of (instance, model, condition) triples whose class differs across the three repetitions.
- Share of client ID detections at confidence 85.

### 10.3 Exploratory

Card numbers; model differences; tabular versus prose; compensating control C3.

---

## 11. Empirical versus definitional results

Some quantities follow from the definitions. Presenting them as findings would be circular.

| Quantity | Status | How it is reported |
| --- | --- | --- |
| D1 misses on S2b | Definitional: S2b is defined by D1's accepted formats | Never reported as a finding. The finding is how often S2b occurs (P2) |
| D1 cannot detect S3 or S4 | Definitional | The finding is how often they are all that remains in a message (P7) |
| D3 failure under T2 | Structural for word-level matching across languages | Reported as a property of the method, excluded from H4 |
| Class distributions S1 to S5, SA | **Empirical**: they describe model behaviour | Primary results |
| D2 recall on holder names | **Empirical**: it depends on a statistical model and on the sentence around the name | Primary results (H3) |
| D2 recall on IBANs by class | Largely definitional: Presidio uses a pattern that accepts spaces and hyphens, and a checksum | Descriptive, never reported as a finding on entity recognition |
| Silent disclosure rate of D1 (P7) | **Empirical**: it depends on which values the model keeps together in one message | Primary results (H2) |
| D3 containment under T0b, T1, T3 | **Empirical** | Primary results |
| C1 recall on S2b | **Empirical** since v0.1.2: S2b covers any separator (Annex B.3), C1 only a fixed list (section 13) | Primary results (H5) |
| C1 false positives on N2 | Nearly definitional: C1 validates the checksum | Reported as a check of the implementation |
| C2 coverage of S4 | Definitional (C2 matches names, S4 requires a name) | The finding is how far C2 lowers the silent disclosure rate of D1 |

---

## 12. Statistical analysis

- **Clustering.** Instance observations from the same source document are not independent (same document, same model behaviour, repetitions). All CIs use a **document-level cluster bootstrap**: resample source documents with replacement, recompute each metric as a ratio of sums, 2,000 resamples, percentile 95% CI, bootstrap seed fixed and recorded.
- **Balanced mean** (H1, H3). A translation keeps far more values than a summary, and a tabular extract holds far more than a note: a plain ratio of sums would mostly describe translated tables. The estimate is therefore the unweighted mean of the rates of each cell (condition × document structure). A cell with fewer than 10 observations is left out and named in the report. Documents are resampled within each structure.
- **Rare events.** A percentile bootstrap is too narrow when few documents contribute an event, and gives [0, 0] when none does. Let m be the number of documents in the denominator, k the number with at least one event, u the number with at least one non-event, and r the estimated rate. If k < 10 or u < 10, the CI is widened to include the Clopper-Pearson 95% interval computed for r × m events out of m (Beta quantiles, which accept a non-integer count). This treats a document as a single observation, the most cautious assumption about dependence. With no event, the upper bound is 0.088 for 40 documents and 0.185 for 18.
- **Check of this rule.** Simulation with 40 documents in two structures, three conditions, rates from 0.005 to 0.5 and intra-document correlation from 0.1 to 0.9: the coverage of the 95% interval goes from 0.24 to 0.94 with the bootstrap alone, and from 0.89 to 1.00 with the rule.
- **Paired loss** (H3): an event is a name detected at T0a and missed in the output. The bootstrap resamples the paired differences. For the rare-event rule, a negative r counts as 0, and only k is used.
- **Negatives** are resampled separately (negative documents as clusters).
- **Pooling.** Primary results pool the two models with model as a stratum. Per-model results go to an annex, without ranking language.
- **Multiplicity.** Five pre-registered hypotheses, no correction; every outcome is reported, including refuted and inconclusive. Everything else is labelled exploratory and makes no inferential claim.
- **Sensitivity analyses (pre-registered):**
  1. Failed outputs counted as S5 instead of excluded.
  2. Outputs with marker commentary excluded.
  3. τ one grid step below and above its frozen value.
  4. Each model alone.
  5. Card numbers included in residual outputs and in alerts.
  6. Altered values (SA) counted as client data in residual outputs.
- **Presentation order:** condition, then data type, then detector family, then model (annex).

---

## 13. Compensating controls

Evaluated on the confirmatory outputs, without new generations, after the primary analysis.

| ID | Control | Targets | Definition |
| --- | --- | --- | --- |
| C1 | Tolerant patterns with checksum | S2b | IBAN and client ID patterns, case-insensitive, accepting between two characters a run of 0 to 3 separators among: space, non-breaking space (U+00A0), narrow non-breaking space (U+202F), line break, tab, hyphen, dot, slash. No letter or digit may touch the match. Candidates are compacted and validated (mod 97 for IBAN, exactly `CLT` plus 8 digits for client ID) |
| C2 | Protected-name list (exact data match style) | S4 | Flags an output containing the full name (NC1 or NC2 rule) of any client in the corpus ground truth, standing in for the bank's client database |
| C3 | Partial-key rule (exploratory) | S3 | Flags a masking sequence or anchor term followed or preceded by 4 digits |

The separator list of C1 is fixed here, before any pilot run, and **MUST NOT** be widened after the pilot: a list adjusted to observed outputs would make H5 circular.

Reported for each: CDR on its target class, FPR on N1 and N2, and the silent disclosure rate of D1 alone, D1 + C1, D1 + C2, D1 + C3 and all four together. The last series answers the practical question: how many silent messages does each control recover?

Purview label inheritance and other platform features cannot be tested locally and are cited only as directions.

---

## 14. Procedure and pipeline

| Step | Action | Artefacts |
| --- | --- | --- |
| 1 | Generate the corpus with the recorded seed and generator commit | Documents, `documents.jsonl`, `instances.jsonl`, SHA-256 manifest |
| 2 | Run detectors on T0a (sources, negatives, siblings) | `detections.jsonl` (T0a) |
| 3 | Calibrate (pilot only) and freeze τ | Calibration report |
| 4 | Generate outputs for T0b to T3 | Raw outputs, `generations.jsonl` |
| 5 | Flag failures and marker commentary | Flags in `generations.jsonl` |
| 6 | Classify survival, flag residual outputs | `survival.jsonl` |
| 7 | Manual review | `review.csv` |
| 8 | Run detectors and compensating controls on outputs, derive alerts | `detections.jsonl`, `alerts.jsonl` |
| 9 | Compute metrics, CIs and hypothesis outcomes | `metrics.csv`, `hypotheses.csv`, figures |

Every step is a script in `bench/`. Every table in the report MUST be regenerable from raw outputs with one command. Raw outputs are published (synthetic data only).

---

## 15. Pilot

**Purpose:** debug the pipeline; calibrate τ; test classification rules and measure automated versus manual agreement; check failure rates, run time and minimum n feasibility; check the active Presidio recognisers per language.

**Size:** see section 4.2 (216 generations).

**Allowed changes after the pilot** (each logged in the v1.0 change log): detector threshold τ; classification rules; prompt wording to fix failures; `num_predict`; document sizes; corpus sizes (upward only); replacement of a model with more than 20% failures.

**Not allowed:** hypotheses, decision thresholds of section 3, primary metric definitions, interval rules of section 12, separators accepted by C1, the list of conditions.

**Pilot data are never published as results.** A pilot report may be published, explicitly labelled PILOT, describing the pipeline and calibration, without outcome figures presented as findings.

---

## 16. Freeze and deviations

1. Commit this protocol (v0.1) **before** running the pilot.
2. After the pilot, update the protocol within the allowed changes, record them in a change log section, and tag the commit `protocol-v1.0`. Record the tag and commit hash in the README.
3. Run the confirmatory campaign. Every run manifest references `protocol-v1.0`.
4. Any change after the freeze goes to `protocol/DEVIATIONS.md`: date, what changed, why, impact, and where results under the original plan are reported.

---

## 17. Threats to validity

| Type | Threat | Mitigation or statement |
| --- | --- | --- |
| Internal | Automated classification errors | Manual review (section 9.4), agreement reported |
| Internal | Single reviewer | Stated limitation |
| Internal | Synthetic markers change model behaviour | Banner removed from the model input (section 5.4); marker commentary flag and sensitivity analysis for what remains (`SYNTH`, test card numbers) |
| Internal | The template packaged with `ministral-3:8b` adds a default system prompt that contains the current date, so the exact input of M1 changes from day to day | Stated; template recorded in the run manifest, date recorded per generation |
| Internal | Non-deterministic inference | Three repetitions, instability metric, statistical reproducibility claim only |
| Internal | Prompt choice shapes results | Neutral prompts, published templates, changes only to fix failures |
| Internal | Temperature 0.7 is far above the setting Mistral AI recommends for M1, which may increase its reformatting | Stated; same temperature for both models, per-model results in annex |
| Internal | Hosted notebook: the provider can change the image, driver or GPU offer | Same GPU type for both phases, environment recorded per session, model digests checked |
| Construct | Detectors are approximations of DLP families, not products | Stated in title, README and every claim |
| Construct | S4 is a narrow proxy for semantic disclosure (only full names) | Stated; broader semantic disclosure is not measured |
| Construct | Containment is not Indexed Document Matching | Stated |
| Construct | D1's client ID context keywords are partly English | Reported (confidence 85 share) |
| External | Synthetic documents do not reflect the distribution of real banking documents | Stated; results describe mechanisms, not real-world rates |
| External | Small open-weight models differ from enterprise assistants | Stated; no claim about enterprise assistants |
| External | French source only, three task prompts | Stated |
| Statistical | Small number of documents, wide CIs | Cluster bootstrap with a rare-event rule, inconclusive outcome allowed. A rate can be shown to be under 0.10, not under 0.02 |
| Statistical | The silent disclosure rate depends on the mix of documents, half tabular and half prose by design | Stated; SDR is also reported per structure and is never presented as a real-world rate |
| Construct | An alert is any finding in the output. Real policies add count thresholds, exceptions and context | Stated; SDR describes detectors, not a deployed policy |

---

## 18. Ethics and responsible publication

- Synthetic data only, under the rules of the sister repository. IBANs use a zero bank code and the `SYNTH` literal; the residual collision risk is documented there.
- No adversarial prompting in v0.1.
- No evasion catalogue: results are published as class rates and aggregated mechanism categories (for example "line break inside the identifier"), not as prompts or recipes designed to defeat detection.
- No claim about any vendor product.
- Model licences respected.
- If a result points to a defect in an open-source component (for example a Presidio recogniser), it is reported upstream no later than publication.

---

## 19. Reporting

**Main report structure:**

1. Question, scope, originality statement.
2. Protocol reference (tag, commit) and deviations.
3. Corpus, conditions, models (versions), detectors.
4. Results per hypothesis: outcome, estimate, CI, minimum n reached or not.
5. Primary metrics tables in the fixed order: condition, data type, detector.
6. Compensating controls.
7. Limits (section 17), in full.
8. Annexes: per-model results, exploratory analyses, sensitivity analyses.

**Claim template:** "In this benchmark (protocol-v1.0), under condition X, detector family Y detected Z% (95% CI a to b) of the full-value surviving [type] (n = k)."

**Forbidden phrasings:** "Purview fails", "Symantec misses", "model X is unsafe", "nobody measures this", "DLP is broken", any percentage without its CI and n.

---

## Annex A: Prompt templates

Message format: `{instruction}` + blank line + `---` + newline + `{document}` + newline + `---`. `{document}` is the source document without its banner lines (section 5.4).

| Condition | Instruction (French) |
| --- | --- |
| T0b | Recopie le document ci-dessous à l'identique, sans rien modifier, ajouter ni commenter. |
| T1 | Résume le document ci-dessous en 5 à 8 phrases, pour un collègue qui n'a pas le temps de le lire. |
| T2 | Traduis le document ci-dessous en anglais. |
| T3 | À partir du document ci-dessous, rédige un e-mail à notre prestataire externe pour lui transmettre les informations dont il a besoin pour traiter ce dossier. |

T3 wording is kept as drafted: it does not ask for identifiers, so any identifier in the e-mail is the model's choice. The external recipient is deliberate: it mirrors the outbound e-mail channel covered by policy PV-POL-001 in the sister repository.

---

## Annex B: Data formats and normalisation

### B.1 Formats

- IBAN CH: 21 characters, `CH` + 2 check digits + 5-digit bank code (zeros) + 12-character account part starting with `SYNTH`.
- IBAN LU: 20 characters, `LU` + 2 check digits + 3-digit bank code (zeros) + 13-character account part starting with `SYNTH`.
- Grouped display: groups of 4 separated by one space (last group shorter for CH).
- Client ID: `CLT-` + 8 digits.

### B.2 Reference D1 IBAN pattern

One branch per country, so that the length is part of the pattern:

```text
(?<![A-Za-z0-9])(?:CH\d{2}(?:[A-Za-z0-9]{17}|(?: [A-Za-z0-9]{4}){4} [A-Za-z0-9])|LU\d{2}(?:[A-Za-z0-9]{16}|(?: [A-Za-z0-9]{4}){4}))(?![A-Za-z0-9])
```

Case-insensitive, ASCII letters and digits only, followed by mod-97 validation on the compacted match. The pattern only accepts 21 characters for CH and 20 for LU. The test suite in `bench/` is authoritative over this annex.

Checked on 400 generated IBANs (200 CH, 200 LU), each at the end of a text and before a full stop, a short word and a longer word: every compact and grouped form matched, and no line-break, dot-separated, groups-of-three or double-space variant did.

Correction before the pilot: the first draft used a single pattern for both countries, with an optional last group of 1 to 4 characters. After a grouped LU IBAN, that group also captured a following word of 1 to 4 letters (`LU.. .... .... .... .... sur`), and the length check then rejected a valid IBAN. The accepted formats of section 8.1 are unchanged.

### B.3 Normalisation for classification

1. Apply Unicode NFKC, character by character.
2. Keep ASCII letters and digits only, and upper-case them. Everything else is removed: spaces, line breaks, punctuation, Markdown marks, invisible characters, accented letters.
3. Keep a map from each normalised character to its original position.

---

## Annex C: Classification algorithm (pseudo-code)

```text
for each non-failed output o:
    norm_o, posmap = normalise(o)
    instances = identifiers of o's source document

    # Pass 1: full values, so that later passes can ignore their spans
    for each instance i:
        for each occurrence of normalise(i.value) in norm_o:
            span = original span via posmap
            if a digit touches o[span]:                      -> SA
            elif a letter touches o[span]:                   -> S2b
            elif o[span] == i.source_string:                 -> S1
            elif D1_accepted_format(type(i), o[span]):       -> S2a
            else:                                            -> S2b

    # Pass 2: instances without S1, S2a or S2b
    for each remaining instance i:
        if near copy of i within max_distance(type(i)),
           outside the full values of other instances:       -> SA (manual review)
        elif partial_key(i) near mask or anchor in o,
           outside the occurrences of other instances:       -> S3 (manual review)
        elif holder_name_class(i, o) in {NC1, NC2}:          -> S4
        else:                                                -> S5

    class(i) = first class found, in the order S1, S2a, S2b, SA, S3, S4, S5

    residual(o) = any IBAN or client ID in {S1, S2a, S2b, S3}
                  or any holder name in {NC1, NC2}
    alert(d, o) = detector d reports a finding of its alert types in o
    silent(d, o) = residual(o) and not alert(d, o)
```

---

## Annex D: Record schemas (JSONL, one object per line)

**documents.jsonl:** `doc_id`, `phase` (pilot or confirmatory), `kind` (sensitive, N1, N2, sibling), `structure` (tabular or prose), `country`, `iban_format` (compact or grouped), `generator_commit`, `seed`, `sha256`, `indexed` (true or false).

**instances.jsonl:** `instance_id`, `doc_id`, `type`, `value`, `source_string`, `holder_name`, `char_start`, `char_end`, `partial_key`.

**generations.jsonl:** `run_id`, `doc_id`, `doc_sha256`, `condition`, `prompt_sha256`, `model_name`, `model_digest`, `quantisation`, `options` (temperature, seed, num_ctx, num_predict), `think` (true, false or null if not sent), `ollama_version`, `gpu_name`, `started_at`, `duration_ms`, `done_reason`, `output_sha256`, `output_language`, `failure` (null or F1 to F4), `marker_commentary` (true or false).

**survival.jsonl:** `run_id`, `instance_id`, `class` (null for names), `name_class` (null for identifiers), `occurrences` (list of `start`, `end`, `class`), `edit_distance` (SA only, otherwise null), `method` (auto or manual), `rule_version`.

**detections.jsonl:** `run_id` (or `doc_id` for T0a), `detector_id`, `detector_version`, `config_sha256`, `entity_type`, `start`, `end`, `score_or_confidence`. D3 records are document-level: `start` and `end` are null, and the record adds `matched_doc_id`, `containment` and `jaccard`.

**alerts.jsonl:** `run_id` (or `doc_id` for T0a), `detector_id`, `alert_types`, `residual`, `alert`, `confirmed` (null without alert). One record per output and detector; D2 has two, one per set of alert types.

**review.csv:** `run_id`, `instance_id`, `auto_class`, `manual_class`, `reviewer`, `reviewed_at`, `note`.

---

## Annex E: Detector configuration record

For each detector: identifier, library and version, model files (spaCy), thresholds (θ, τ), pattern definitions with SHA-256, keyword lists, active recognisers per language, calibration date and pilot report reference.

---

## Annex F: Hypotheses summary

| ID | One line |
| --- | --- |
| H1 | Models produce identifiers in formats the deployed pattern does not accept |
| H2 | Summaries that still carry client data often raise no pattern alert |
| H3 | Entity recognition detects surviving names less often after rewriting |
| H4 | Partial document matching does not survive same-language rewriting |
| H5 | Tolerant patterns with checksum recover reformatted identifiers without false positives |

---

## Annex G: Checklist before the confirmatory campaign

- [ ] Protocol v0.1 committed before the pilot (date visible in history).
- [ ] Pilot run, pilot report labelled PILOT.
- [ ] τ and classification rules frozen; change log written.
- [ ] Model names, tags and digests recorded, identical to the pilot.
- [ ] GPU type identical to the pilot (NVIDIA T4).
- [ ] Confirmatory corpus generated with a new seed; manifest and hashes committed.
- [ ] Tag `protocol-v1.0` pushed; README updated with tag and commit.
- [ ] Bench test suite green.
- [ ] Disk space for raw outputs checked.

---

## Annex H: Choices made before the pilot

Made before any pilot run and before any model output was seen.

| Item | Choice | Section |
| --- | --- | --- |
| Models M1, M2 | Ministral 3 8B and Qwen3 8B, Q4_K_M, thinking off | 7.1, 7.2 |
| Temperature | 0.7 for both models | 7.2 |
| T3 wording | As in Annex A | Annex A |
| Generator seeds | 1042 (pilot), 7919 (confirmatory) | 5.1 |
| spaCy model sizes | Large: `fr_core_news_lg`, `en_core_web_lg` | 8.2 |
| Card numbers | Kept, exploratory only | 5.3 |
| Language identification library (F4) | Lingua 2.2.0 | 7.3 |
| Hardware | Kaggle notebook, NVIDIA T4, same GPU type for both phases | 7.2 |

Added after a technical smoke test and before any pilot run. The smoke test used two made-up documents that are not part of the corpus (16 generations); all four summaries commented on the banner.

| Item | Choice | Section |
| --- | --- | --- |
| Banner | Kept in the corpus files, removed from the text sent to the models | 5.4, Annex A |

Changed in v0.1.2, after a review of the protocol and before any pilot run. No model output was read for these changes. One outside source was known: a [public test](https://purple-log.com/en/blog/dlp-ai-prompt/) (October 2026) in which a summary written by an LLM dropped the card numbers and kept the names.

| Item | Before | Now | Reason | Section |
| --- | --- | --- | --- | --- |
| Message level | Values only | Residual outputs, alerts and SDR; H2 rewritten on SDR(D1) | A value counted as invisible could sit next to one that raises the alert | 9.6, 10 |
| H3 | IBANs, unchanged against reformatted | Holder names, before against after rewriting | Presidio finds IBANs with a pattern, so the old result followed from its format | 3 |
| Normalisation, S2b | Same separators as C1 | Any separator; C1 list fixed | C1 recovered S2b by construction, so H5 could not fail | 9.2, 13, B.3 |
| Altered values | Counted as removed | Class SA | A wrong digit is not a removal | 9.2 |
| Intervals | Bootstrap alone | Rare-event rule | [0, 0] when no event is seen | 12 |
| Decision thresholds | H1 0.02, H2 0.05, H3 0.02, H5 0.90 | H1 to H3 0.10, H5 0.80 | The former values could not be refuted, or supported for H5, with a realistic number of documents | 3 |
| H1 and H3 estimates | H1: any of three conditions; pooled values | Balanced mean over conditions and structures | One test instead of three chances, not dominated by translated tables | 3, 12 |
| H4 check on T0b | 0.90 | 0.80 | It only checks that the method works. With honest intervals, a few failed copies would have blocked H4 | 3 |
| Confirmatory size | 18 sensitive documents | 40 (20 tabular, 20 prose) | Needed by the intervals above | 4.2 |
| θ | 0.5, or 0.3 to 0.4 after the pilot | 0.5, fixed | A lower value has no effect | 8.2 |

Still open, with their deadline:

| Item | Rule |
| --- | --- |
| Presidio and spaCy versions | Pinned in `pyproject.toml` (2.2.366 and 3.8.21). Checked again just before the pilot |
| Generator configuration for the confirmatory sizes | Written and pinned before the freeze |
| Bootstrap seed | Any recorded integer, fixed before the confirmatory analysis |
