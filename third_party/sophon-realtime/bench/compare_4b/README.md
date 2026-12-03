# Sophon-Realtime-4B vs Haru-4B, PersonaPlex-7B and Moshi: same questions, same pipeline, same judge

Everything behind the comparison in our [write-up](https://www.adventists.ai/research/sophon-4b-compare/) ([中文](https://adventists.cn/research/sophon-4b-compare/)): protocol, model settings, scripts, and every model's answer to every question with its score. Rerun it, or check any single item.

![Results](assets/compare_4b_en.png)

▶ **[Watch: the same spoken question to all four models (75 s video)](https://huggingface.co/datasets/adventists-ai/sophon-realtime-4b-compare/resolve/main/assets/compare_4b_video.mp4)** · [full write-up](https://www.adventists.ai/research/sophon-4b-compare/)

## Results (English, spoken questions in, spoken answers out)

| | **Sophon-Realtime-4B** | Haru-4B | PersonaPlex-7B | Moshi-7B |
|---|---|---|---|---|
| VoiceBench AlpacaEval (1–5, 199 items) | **4.30** | 1.81 | 3.20 | 2.62 |
| VoiceBench CommonEval (1–5, 200 items) | **3.57** | 1.84 | 2.57 | 2.15 |
| VoiceBench SD-QA, US accent (553 items) | **42.1%** | 13.7% | 25.7% | 30.0% |
| Big Bench Audio (500 items, even ids) | **45.4%** | 15.8% | 24.8% | 27.8% |
| Full-Duplex-Bench v1.0 turn-taking (4-task avg) | **96.3** | 64.7 | 68.7 | 49.4 |

Turn-taking: Sophon and Haru measured with the official FDB scripts; PersonaPlex and Moshi computed from the official FDB results with the same 4-task average (two pause tasks, smooth turn-taking, user interruption).

## Multilingual (10 languages × 50 spoken questions; Haru on the 9 it supports)

30 questions from VoiceBench SD-QA (with reference answers) and 20 from AlpacaEval (open-ended), translated by GPT-4.1 into natural spoken form and voiced by gpt-4o-mini-tts with native-speaker instructions. Haru got a character card and a reference voice in each language, since it follows the language of its reference voice.

| Open-ended (1–5) | zh | en | fr | es | it | de | pt | ru | ja | ko |
|---|---|---|---|---|---|---|---|---|---|---|
| Sophon-Realtime-4B | **3.6** | **3.5** | **3.0** | **3.0** | 2.9 | **2.8** | **2.5** | **2.1** | **1.8** | **1.9** |
| Haru-4B | 1.1 | 1.9 | 1.1 | 1.1 | — | 1.1 | 1.5 | 1.2 | 1.1 | 1.4 |

| Speech in the right language | zh | en | fr | es | it | de | pt | ru | ja | ko |
|---|---|---|---|---|---|---|---|---|---|---|
| Sophon-Realtime-4B | 100% | 100% | 84% | 86% | 64% | 70% | 38% | 56% | 82% | 78% |
| Haru-4B | 88% | 100% | 52% | 14% | — | 44% | 98% | 48% | 30% | 76% |

Our own reading: Sophon-Realtime-4B is best in Chinese and English, usable in French, Spanish, Italian and German, and not yet good in Japanese, Korean, Portuguese (often answers in Spanish) or Russian. The translated SD-QA items are hard trivia for every model outside English (Sophon: en 46.7%, zh 20%, others 7–27%; Haru 0–3%); see `results/multilingual_*.jsonl`.

## Protocol (identical for every model)

1. A new conversation for every question.
2. Let the model greet first: play silence and ask 1.6 s after it stops talking (2 s if it never speaks, at most 8 s). Full-duplex models often open with a greeting and ignore a question that arrives while they talk; this step avoids penalising that.
3. Play the spoken question.
4. Keep playing silence until the model has been quiet for 4 s (at most 60 s; stop after 20 s if it never answers).
5. Score the model's own answer:
   - VoiceBench: the model's text output, official `api_judge.py` prompts and judge (gpt-4o-mini, n=3, temperature 0.5), open-ended = mean score, SD-QA = majority Yes/No.
   - Big Bench Audio: the transcript of the spoken answer (whisper-large-v3-turbo), judged by GPT-4.1 on the final answer only.
   - Multilingual: the spoken answer transcribed with the language forced to the question's language, same VoiceBench judge; digits and words count as the same answer.

## Model settings

| Model | Weights | Code | Settings |
|---|---|---|---|
| Sophon-Realtime-4B | `adventists-ai/Sophon-Realtime-4B-Flash` | this repo, `flash/` (vLLM-Omni) | default; VoiceBench and BBA answers are the per-item outputs from our v1.4 release, re-scored here |
| Haru-4B | `higurashi-ai/Haru-4B` | official `haru` package (+ flash-linear-attention kernels) | assistant character card, English native reference voice; temperature 0.7, top-k 25, guidance 1.5 (defaults) |
| PersonaPlex-7B | `nvidia/personaplex-7b-v1` | official repo (`moshi` fork) | README's assistant prompt ("You are a wise and friendly teacher…"), voice NATF2, temperature 0.8 / 0.7, top-k 250 / 25 (defaults) |
| Moshi-7B | `kyutai/moshiko-pytorch-bf16` | official `moshi` package | defaults: temperature 0.8 / 0.7, top-k 250 / 25 |

Weights were downloaded from the official ModelScope mirrors of these repos.

## Is the pipeline fair to the other models?

- **Moshi scores higher here than on the official VoiceBench leaderboard:** AlpacaEval 2.62 vs 2.01, CommonEval 2.15 vs 1.60, SD-QA 30.0% vs 15.6%. If anything, our pipeline is generous to the other models.
- **Our own numbers reproduce our release numbers** when re-scored with the same judge: AlpacaEval 4.30 (released 4.28), CommonEval 3.57 (3.60), Big Bench Audio 44.3% on all 1,000 items (released 44.3%).
- **We gave Haru what it needs:** the first run used a reference voice with the wrong accent and Haru answered English questions in Chinese; the numbers above use an English native reference voice, and a card in each language for the multilingual test.

## Files

- `results/voicebench_<model>.jsonl`: question, reference, the model's answer, the judge's raw outputs and the score.
- `results/bigbenchaudio_<model>.jsonl`: question id, category, official answer, the model's text, transcript of its speech, correct or not.
- `results/multilingual_<model>.jsonl`: language, question, transcript (detected language and forced language), score.
- `multilingual/`: the 50 English items, translations, and Haru's per-language cards.
- `scripts/`:
  - runners: `run_sophon_realtime.py`, `run_haru.py`, `run_moshi_personaplex.py`;
  - data prep: `prep_voicebench.py`;
  - transcription: `asr_english.py`, `asr_multilingual.py`;
  - judges: `judge_voicebench.py` (+ `prompts.py`, copied from VoiceBench), `judge_bigbenchaudio.py`, `judge_multilingual.py`.

Question audio is not redistributed: get it from [VoiceBench](https://huggingface.co/datasets/hlt-lab/voicebench) and [Big Bench Audio](https://huggingface.co/datasets/ArtificialAnalysis/big_bench_audio).

## Limits

- Big Bench Audio uses the 500 even-numbered items for all four models.
- One run per item, with sampling; expect a few points of run-to-run noise.
- Judges are LLMs. We used the benchmarks' own judges and prompts and publish every raw judgement.
- Multilingual questions are machine-translated and synthetic speech.
