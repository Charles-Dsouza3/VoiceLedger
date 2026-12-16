# Multilingual extraction evaluation

The 120 generated scripts contain 30 development and 90 test entries. The training command fits conditional phrase mappings from development entries only. Handwritten catalogue and unit rules supplement those mappings. The test scripts share templates with development scripts. They measure extraction from clean reference text. They cannot measure speech recognition.

| Text group | Requests | Item recall before → after | Fully extracted before → after | Final precision |
|---|---:|---:|---:|---:|
| English | 30 | 88% → 100% | 53% → 77% | 100% |
| Hindi | 30 | 40% → 77% | 0% → 47% | 95% |
| Hinglish | 30 | 91% → 91% | 17% → 67% | 96% |
| Overall | 90 | 73% → 89% | 23% → 63% | 97% |

The evaluator counted four text requests with a wrong item without a specific warning and eleven with a silent omission. These categories may overlap. The UI always requires owner approval for orders. Compare every line with the source.

See LOCAL_RESULTS.md for the separate five-clip development evaluation on Whisper small. These clips informed the hand-written rules and decoding experiments. The original baseline recovered 6 of 10 items and fully extracted 1 of 5 requests. The revised pipeline recovered 9 of 10 and fully extracted 2 of 5. Two recordings deliberately require disambiguation. One Hindi quote still needs manual review. One clip was skipped for WER due to a script mismatch. No acoustic model weights were updated. No hosted tiny or cloud model scores are implied.

Run from backend with project dependencies installed.

    python -m app.train
    python -m app.benchmark_text
    python -m app.benchmark_local

The final command requires the original audio files. Future validation should include new speakers, background noise, accents, changed product names, quantities and adversarially similar SKUs. Freeze an independent audio test set before further development.
