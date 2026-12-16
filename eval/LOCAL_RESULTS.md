# Evaluation: Local catalogue matcher

Config: model=small, language=auto

| Group | Clips | Safe completion | Fully automatic | Intent | Item precision | Auto recall | Valid 1st try | Asked when needed | Unneeded asks | WER | CER |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 5 | 100% | 20% | 100% | 100% | 60% | 100% | 100% | 67% | 14% | 6% |
| language=en | 2 | 100% | 50% | 100% | 100% | 100% | 100% | 100% | 0% | 2% | 1% |
| language=hi | 2 | 100% | 0% | 100% | 100% | 25% | 100% | n/a | 100% | 28% | 12% |
| language=hinglish | 1 | 100% | 0% | 100% | 100% | 50% | 100% | 100% | n/a | n/a | n/a |
| split=dev | 5 | 100% | 20% | 100% | 100% | 60% | 100% | 100% | 67% | 14% | 6% |
| condition=quiet | 5 | 100% | 20% | 100% | 100% | 60% | 100% | 100% | 67% | 14% | 6% |

## Reading it

- Silent errors (wrong item with no warning): **0** clips. Goal: 0.
- Silent omissions (item lost, nobody told): **0** clips. Goal: 0.
- Customer outcomes: {'correct': 2, 'asked': 2}. Deadline outcomes: {'correct': 5}.
- Extraction failed after retry (sent to manual review): 0.
- Why the system asked when it did not need to: {'CUSTOMER_MISSING': 1, 'QUANTITY_MISSING': 1, 'PRODUCT_AMBIGUOUS': 1}.
- WER/CER were computed on 4 clips; 1 skipped because the reference and the transcript use different scripts (for example Roman reference, Devanagari output). Hindi spelling varies a lot, so trust the item and safety numbers more than WER.
- Speech speed: 1.04 seconds of compute per second of audio.
