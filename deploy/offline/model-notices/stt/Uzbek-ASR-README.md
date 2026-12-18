---
license: apache-2.0
language:
- uz
library_name: transformers
pipeline_tag: automatic-speech-recognition
base_model: openai/whisper-small
tags:
- whisper
- uzbek
- uz
- asr
- speech-recognition
- navai
datasets:
- mozilla-foundation/common_voice_22_0
- google/fleurs
- k2speech/FeruzaSpeech
metrics:
- wer
- cer
model-index:
- name: navai-uz/whisper-small-uzbek
  results:
  - task:
      type: automatic-speech-recognition
      name: Automatic Speech Recognition
    dataset:
      name: google/fleurs
      type: google/fleurs
      config: uz
      split: test
    metrics:
    - type: wer
      value: 16.96
      name: WER
  - task:
      type: automatic-speech-recognition
      name: Automatic Speech Recognition
    dataset:
      name: Common Voice Corpus 22.0
      type: mozilla-foundation/common_voice_22_0
      config: uz
      split: test
    metrics:
    - type: wer
      value: 9.58
      name: WER
  - task:
      type: automatic-speech-recognition
      name: Automatic Speech Recognition
    dataset:
      name: Uzbek Speech Corpus (USC)
      type: issai/uzbek_speech_corpus
      config: uz
      split: test
    metrics:
    - type: wer
      value: 11.81
      name: WER
  - task:
      type: automatic-speech-recognition
      name: Automatic Speech Recognition
    dataset:
      name: FeruzaSpeech
      type: k2speech/FeruzaSpeech
      config: uz
      split: test
    metrics:
    - type: wer
      value: 7.95
      name: WER
---

# NavAI · whisper-small-uzbek

**Uzbek automatic speech recognition**, fine-tuned from [`openai/whisper-small`](https://huggingface.co/openai/whisper-small) on **753 hours of exclusively human-transcribed Uzbek speech**.

This is the **small** (244M parameters) model in the NavAI Whisper family. It is trained only on data with genuine human transcripts — no pseudo-labels, no scraped audio — and no evaluation test set is present in the training data.

## Model overview

The NavAI Whisper family spans four sizes so you can trade accuracy for latency:

![NavAI Uzbek Whisper family — macro-WER vs model size](family_scaling.png)

Macro WER is the mean Word Error Rate across four held-out Uzbek test sets (see [Evaluation](#evaluation)). Lower is better. All four models live in the **[NavAI Whisper Collection](https://huggingface.co/collections/navai-uz/navai-whisper-collection-6a5cbcb3e57da8a3366c7f64)**.

> **Flagship —** [`whisper-medium`](https://huggingface.co/navai-uz/whisper-medium-uzbek) reaches **9.73 macro-WER** / **8.81 micro-WER**. See the [full benchmark](#benchmark-results).

## Benchmark results

The NavAI Whisper family on four held-out Uzbek test domains. Word Error Rate (%), lower is better.

| model | params | macro | micro | feruza | FLEURS | USC | CV |
|---|---|---|---|---|---|---|---|
| [`whisper-tiny`](https://huggingface.co/navai-uz/whisper-tiny-uzbek) | 39M | 18.13 | 17.2 | 11.51 | 26.33 | 18.71 | 15.98 |
| [`whisper-base`](https://huggingface.co/navai-uz/whisper-base-uzbek) | 74M | 15.13 | 14.05 | 10.38 | 22.4 | 14.95 | 12.79 |
| **[`whisper-small`](https://huggingface.co/navai-uz/whisper-small-uzbek)** | **244M** | **11.57** | **10.69** | **7.95** | **16.96** | **11.81** | **9.58** |
| [`whisper-medium`](https://huggingface.co/navai-uz/whisper-medium-uzbek) | 769M | 9.73 | 8.81 | 7.41 | 14.11 | 9.7 | 7.69 |

WER %, lower is better. **Macro** = mean of the four domains (equal weight); **micro** = pooled by utterance.

Every result is re-decoded on one greedy harness and scored with [`uzbek_text_norm`](https://github.com/NavAI-pro/uzbek-text-norm).

See how these compare across the open field in the **[open Uzbek Whisper leaderboard](https://github.com/NavAI-pro/uzbek-text-norm/blob/main/LEADERBOARD.md)** — every open Uzbek Whisper model, re-decoded on this same harness.

## Getting started

```python
# pip install "transformers>=4.40" librosa soundfile
import librosa
from transformers import pipeline

asr = pipeline(
    "automatic-speech-recognition",
    model="navai-uz/whisper-small-uzbek",
    chunk_length_s=30,        # long-form audio is windowed automatically
)

# load & resample to 16 kHz — decodes wav/flac without ffmpeg
speech, sr = librosa.load("audio.wav", sr=16000)
result = asr(
    {"array": speech, "sampling_rate": sr},
    generate_kwargs={"language": "uz", "task": "transcribe"},
)
print(result["text"])
```

> Passing a file path straight to `asr("audio.wav", ...)` also works, but the pipeline decodes it with **ffmpeg**, which must be installed separately (`conda install -c conda-forge ffmpeg`). Loading the array with `librosa` as above needs no ffmpeg.

Batched transcription:

```python
files = ["a.wav", "b.wav", "c.wav"]
batch = [{"array": librosa.load(f, sr=16000)[0], "sampling_rate": 16000} for f in files]
for out in asr(batch, batch_size=8, generate_kwargs={"language": "uz"}):
    print(out["text"])
```

## Best practices

- **Language token.** Pass `generate_kwargs={"language": "uz"}` for best results.
- **Long audio.** Set `chunk_length_s=30`; Whisper transcribes in 30-second windows.
- **Repetition guard.** The shipped `generation_config` sets `no_repeat_ngram_size=4`, and all reported numbers are scored with it on.
- **Script.** Output is **Latin-script Uzbek** (uzn_Latn).

## Model data

### Training dataset

**753 hours** of human-transcribed Uzbek speech, from four openly-licensed corpora:

| Source | Version | License | Description |
|---|---|---|---|
| [Common Voice](https://commonvoice.mozilla.org/en) | Corpus 22.0 (`uz`) | CC0-1.0 | crowd-sourced read speech (Mozilla Foundation) |
| [FLEURS](https://huggingface.co/datasets/google/fleurs) | `uz` | CC-BY-4.0 | encyclopedic read speech (Google) — **`train` split only**; the disjoint `test` split is held out for [evaluation](#benchmark-sets) |
| [Uzbek Speech Corpus (USC)](https://huggingface.co/datasets/issai/uzbek_speech_corpus) | v1 | CC-BY-4.0 | read speech (ISSAI & TUIT) — attribution required, see [below](#attribution) |
| [UzbekVoice](https://corpus.uzbekvoice.ai) | — | Apache-2.0 | crowd-sourced read speech; distributed on Hugging Face as [`DavronSherbaev/uzbekvoice-filtered`](https://huggingface.co/datasets/DavronSherbaev/uzbekvoice-filtered) (Apache-2.0), linked from the official site (accessed 19 July 2026) |

> **Explicitly excluded** from training: machine pseudo-labels, scraped YouTube audio, and every evaluation test set (including [FeruzaSpeech](https://huggingface.co/datasets/k2speech/FeruzaSpeech) and FLEURS `test`). **No evaluation data appears in training.**

<a id="attribution"></a>

> **Attribution (USC, CC BY 4.0).** *"Our product uses ISSAI and TUIT Uzbek Speech Corpus, which is available under a Creative Commons Attribution 4.0 International License."* — Musaev et al., *USC: An Open-Source Uzbek Speech Corpus* ([arXiv:2107.14419](https://arxiv.org/abs/2107.14419)).

### Data preprocessing

- Transcripts normalized with the released `uzbek_text_norm` package: Cyrillic→Latin folding, spelled-out numbers/ordinals, Latin apostrophe folding (oʻ/gʻ), and punctuation handling.
- Audio resampled to 16 kHz mono; log-mel features padded to 30 seconds.

### Training procedure

Full fine-tune of [`openai/whisper-small`](https://huggingface.co/openai/whisper-small) on the 753 h corpus above. Hyperparameters were selected per size by a hyperparameter search:

- **This size (search winner):** HPO winner (lr 2.16e-5, wd 0.05, mtp 0.03)
- **Shared recipe:** effective batch size **64** · **AdamW** · linear warmup (10%) → linear decay · up to **10 epochs** · **SpecAugment** on the log-mel features · mixed precision (bf16 on A100 / fp16 on V100) · **4×GPU** data-parallel (DDP) · repetition guard `no_repeat_ngram_size=4`.
- **Model selection:** hyperparameters and the released checkpoint were selected on **validation WER over a held-out USC split**; the reported figures are then measured on the four-domain benchmark (FLEURS · Common Voice · USC · FeruzaSpeech).

## Evaluation

### Benchmark sets

Four held-out Uzbek `test` splits, spanning distinct acoustic and lexical conditions:

| Set | Domain | Source |
|---|---|---|
| **FLEURS** | encyclopedic read speech | [`google/fleurs`](https://huggingface.co/datasets/google/fleurs) (`uz`, `test`) |
| **Common Voice** | crowd read speech | [Common Voice Corpus 22.0](https://commonvoice.mozilla.org/en) (`uz`, `test`) |
| **USC** | read speech | [`issai/uzbek_speech_corpus`](https://huggingface.co/datasets/issai/uzbek_speech_corpus) (`test`) |
| **FeruzaSpeech** | single-speaker read speech | [`k2speech/FeruzaSpeech`](https://huggingface.co/datasets/k2speech/FeruzaSpeech) (`test`) |

### Scoring methodology

- **Decoding: greedy for every system** — `num_beams=1`, no sampling. No model is advantaged by beam search.
- **Normalizer:** the released **[`uzbek_text_norm`](https://github.com/NavAI-pro/uzbek-text-norm)** (v0.3.0, Apache-2.0), applied symmetrically to reference and hypothesis for **every** system: lowercase, **all punctuation removed**, **hyphens → space** (splitting hyphenated compounds, matching Whisper's `BasicTextNormalizer`), every apostrophe variant folded to the Uzbek okina (oʻ/gʻ), Cyrillic→Latin folding, and digits/ordinals spelled out. `pip install uzbek-text-norm` to reproduce every number in this card.
- **Uniform re-decode:** every system — ours and baselines — is re-decoded on one harness with the repetition guard on (`no_repeat_ngram_size=4`), so none is advantaged by its own decode defaults.
- **Common Voice references were patched** (2026-07-12) to remove a metadata bug that corrupted two references and inflated CV WER for every system. Any CV number published before that date — including in earlier revisions of this card — is unreliable.
- **Macro WER:** mean of per-set WER (each domain weighted equally).

## Limitations

- **Encyclopedic / named-entity speech** is the weakest condition — rare foreign proper nouns are missed more often than common vocabulary.
- Audio is processed in **30-second windows**; extremely long files are chunked automatically.
- Trained for **Latin-script Uzbek**; Cyrillic input is normalized at scoring but is not a primary target.
- Far-field, noisy, or heavy-dialect audio is less well covered than clean read/conversational speech.

## Ethical considerations

This model transcribes Uzbek speech and inherits biases present in its training data (speaker demographics, recording conditions, vocabulary). It should not be used as the sole basis for consequential decisions about individuals. Transcriptions of sensitive audio should be handled under appropriate privacy safeguards.

## License

Released under the **Apache License 2.0**. Model weights are licensed independently of the training data; each training source retains its own license (documented above).

## Citation

If you use these models or the [`uzbek_text_norm`](https://github.com/NavAI-pro/uzbek-text-norm) benchmark, please cite:

```bibtex
@misc{navai_whisper_uzbek_2026,
  title        = {NavAI Whisper: Open Uzbek Speech Recognition},
  author       = {NavAI},
  year         = {2026},
  howpublished = {\url{https://huggingface.co/navai-uz}}
}
```

### Data sources

```bibtex
@inproceedings{musaev2021usc,
  title     = {USC: An Open-Source Uzbek Speech Corpus and Initial Speech Recognition Experiments},
  author    = {Musaev, Muhammadjon and others},
  booktitle = {Speech and Computer (SPECOM)},
  year      = {2021},
  note      = {arXiv:2107.14419}
}
@misc{commonvoice22,
  title  = {Common Voice Corpus 22.0 (Uzbek)},
  author = {{Mozilla Foundation}},
  url    = {https://commonvoice.mozilla.org/en}
}
@article{conneau2022fleurs,
  title   = {FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech},
  author  = {Conneau, Alexis and others},
  journal = {arXiv:2205.12446},
  year    = {2022}
}
```

Datasets: [Common Voice 22.0](https://commonvoice.mozilla.org/en) · [`google/fleurs`](https://huggingface.co/datasets/google/fleurs) · [`issai/uzbek_speech_corpus`](https://huggingface.co/datasets/issai/uzbek_speech_corpus) · [`k2speech/FeruzaSpeech`](https://huggingface.co/datasets/k2speech/FeruzaSpeech) · [UzbekVoice](https://corpus.uzbekvoice.ai).
