<p align="center">
  <img src="docs/assets/banner_v1_en.png" alt="Sophon-Realtime v1: hears your tone, speaks with one" width="880">
</p>

<p align="center">
  <b>English</b> &nbsp;|&nbsp; <a href="README_CN.md">中文</a>
</p>

<h1 align="center">Hears your tone. Speaks with one.</h1>

<p align="center">
  <b>Sophon-Realtime v1 is an open full-duplex voice model family: it listens while you talk, hears <i>how</i> you say things, and answers with a voice that laughs, sighs and breathes when the moment calls for it.</b>
</p>

<p align="center">
  <b>Start with the 4B:</b> it runs on one 24 GB GPU or a 16 GB Mac, leads open models on turn-taking, and you can fine-tune it.<br>
  <a href="https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Flash">Sophon-Realtime-4B-Flash</a> · <a href="finetune/README.md#7-4b-builds-sophon-realtime-4b-tag---flash---e2e">fine-tuning guide</a> · <a href="https://huggingface.co/spaces/adventists-ai/Sophon-Realtime">try it in your browser</a>
</p>

<p align="center">
  <a href="https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Flash"><img src="https://img.shields.io/badge/%F0%9F%A4%97%204B%20Flash-Hugging%20Face-yellow" alt="4B Flash on Hugging Face"></a>
  <a href="https://huggingface.co/adventists-ai/Sophon-Realtime-v1"><img src="https://img.shields.io/badge/%F0%9F%A4%97%20Tag-Hugging%20Face-yellow" alt="Tag on Hugging Face"></a>
  <a href="https://huggingface.co/adventists-ai/Sophon-Realtime-32B-Flash"><img src="https://img.shields.io/badge/%F0%9F%A4%97%20Flash-Hugging%20Face-yellow" alt="Flash on Hugging Face"></a>
  <a href="https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Tag"><img src="https://img.shields.io/badge/Tag-ModelScope-624aff" alt="Tag on ModelScope"></a>
  <a href="https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Flash"><img src="https://img.shields.io/badge/Flash-ModelScope-624aff" alt="Flash on ModelScope"></a>
  <a href="https://huggingface.co/spaces/adventists-ai/Sophon-Realtime"><img src="https://img.shields.io/badge/%F0%9F%A4%97%20Try%20it-Hugging%20Face%20Spaces-22D3A6" alt="Try it on Hugging Face Spaces"></a>
  <a href="https://www.modelscope.ai/studios/AdventistsAI/Sophon-Realtime"><img src="https://img.shields.io/badge/Try%20it-ModelScope-22D3A6" alt="Try it on ModelScope"></a>
  <a href="tel:+16505474466"><img src="https://img.shields.io/badge/%F0%9F%93%9E%20Call%20it-%2B1%20650--547--4466-22D3A6" alt="Call it: +1 650-547-4466"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0"></a>
</p>

## Demo

Real conversations with Sophon-Realtime, recorded as they happened: no edits, no speed-up. Turn the sound on.

https://github.com/user-attachments/assets/4d6c74f5-3bbf-4dc2-8b11-f90ff85de4a2

<details>
<summary>Chinese demo</summary>

https://github.com/user-attachments/assets/1d9442ef-84b0-45a3-acd4-2d05a9562397

</details>

## Highlights

- **VoiceBench 82.8 and Big Bench Audio 81.8%: the strongest brain among open full-duplex models.** #1 among open full-duplex models on both; level with GPT-4o-mini-Audio on VoiceBench. All three builds share this brain.
- **Paralinguistic understanding 48.6, #1 overall: it hears your tone.** Ahead of Gemini 3.8 Flash (46.9) and Qwen3-Omni (44.6) on LISTEN, StressTest and MSPB. It hears emotion, emphasis, sarcasm, laughter and sighs straight from your voice. Its ears are [DuplexJev](https://github.com/adventists-ai/duplexjev), our open speech-decision model.
- **NVV-SuperBench 0.86 (Chinese) and 0.80 (English) with the Tag build: it speaks with tone.** The model decides from the conversation when to laugh, sigh, breathe or clear its throat, and the voice performs it instead of reading the tag aloud.
- **Speaks your language: Chinese, English and five European languages, with more on the way.** Italian, German, Spanish, French and Portuguese work out of the box, Japanese runs on Flash and 4B-E2E, Russian on Flash, and Korean is next. See [Languages](#languages).
- **Full-Duplex-Bench v1.0 turn-taking 97.3 (32B) and 96.3–98.6 (4B builds): #1 among open models, level with closed GPT-Realtime (96.0).** It waits through your pauses, takes its turn on time and stops when you cut in (PersonaPlex 68.7, Haru-4B 64.7, Moshi 49.4). The 4B builds run on one consumer GPU or a Mac.
- **Fast, and faster than at launch: first audio in about 0.22 s with Flash and 0.25 s with E2E.** It listens the whole time you talk and drafts its reply as you go. When you cut in, it stops and answers your new question. It stays fast under load: 40 users on one GPU still get first audio in about 0.33 s (Flash).
- **Full-Duplex-Bench v3 tool calling: Pass@1 48%, ahead of Grok (43%), with a 100% response rate: it gets work done.** [Live mode](live/README.md) lets it work together with a larger backend model, and it is compatible with the OpenAI GPT-Live interface format. Every reply comes with an auditable transcript.
- **One 80 GB GPU for every build, one command.** Tag and Flash are served by vLLM-Omni; up to 16 (Tag, E2E) or 40 (Flash) concurrent users per GPU. Native support is being upstreamed into vLLM-Omni ([#11149](https://github.com/vllm-project/vllm-omni/pull/11149), in review); in our tests it is as fast or faster. Apache-2.0 code and weights, free for commercial use.

<p align="center">
  <img src="docs/assets/bench/fdb1_turn_en.png" width="49%" alt="Full-Duplex-Bench v1.0 turn-taking, open models">
  <img src="docs/assets/bench/voicebench_en.png" width="49%" alt="VoiceBench overall, full-duplex models">
</p>
<p align="center">
  <img src="docs/assets/bench/bba_en.png" width="49%" alt="Big Bench Audio">
  <img src="docs/assets/bench/fdb3_en.png" width="49%" alt="Full-Duplex-Bench v3 tool use, Pass@1">
</p>
<p align="center">
  <img src="docs/assets/bench/paraling_en.png" width="49%" alt="Paralinguistic understanding, public benchmarks combined">
</p>
<p align="center">
  <img src="docs/assets/bench/nvv3_en.png" width="98%" alt="NVV-SuperBench, non-verbal sounds in speech, three builds">
</p>

<sub>Self-run unless noted. Full-Duplex-Bench v1.0: mean of the two pause-handling sets, smooth turn-taking and user interruption, official scripts and the official rule that only speech inside the test window counts (since 2026-11-27; our earlier scorer also counted words spoken after the window and gave lower numbers, e.g. 32B 94.0, 4B-Tag 94.3); Haru-4B self-run with its own server and default character card, other models from the FDB official table. VoiceBench: official evaluators with a gpt-4o-mini judge; AlpacaEval on the standard 199-question subset. Big Bench Audio: GPT-4.1 judges the transcript of the spoken answer; other models from Artificial Analysis. Full-Duplex-Bench v3: best of several runs; other systems from the FDB v3 paper (Apr 2026). Paralinguistic understanding: same prompts and option rotation for every model. NVV-SuperBench: official prompts and metric, 50 items per class per language, Gemini 3 Flash judge; the three builds speak the same tagged reply texts in the Chelsie voice. Latency and concurrency: one H100 80 GB, users arriving within 10 s.</sub>

## News

- **2026-12-01 · Same exam, four open models:** the 4B leads Haru-4B, PersonaPlex-7B and Moshi on every test. [Results](bench/compare_4b/README.md)
- **2026-11-30 · Call it:** +1 650-547-4466, just dial and talk.
- **2026-11-30 · LiveKit and Pipecat:** use Sophon as your agent's voice, about 0.05 s added. [Guide](docs/frameworks.md)
- **2026-11-29 · Fine-tune the 4B** on one GPU (~12 GB). [Guide](finetune/README.md#7-4b-builds-sophon-realtime-4b-tag---flash---e2e)
- **2026-11-24 · Try it in your browser**, no GPU, no sign-up. [Hugging Face Space](https://huggingface.co/spaces/adventists-ai/Sophon-Realtime)

<details><summary>Older news</summary>

- **2026-11-19 · SillyTavern plugin:** call your character in real time. [sophon-sillytavern](https://github.com/adventists-ai/sophon-sillytavern)
- **2026-11-18 · v1.5:** the 4B on a 24 GB GPU (4-bit) or a 16 GB Mac. [Details](#smaller-machines)
- **2026-11-16 · v1.4: Sophon-Realtime 4B**, Tag, Flash and E2E on one consumer GPU. [Details](#4b-builds)
- **2026-11-14 · Hosted API**, OpenAI Realtime compatible, 3 free hours. [Console](https://api.adventists.ai/console/)
- **2026-11-13 · Mac:** runs locally on Apple silicon with MLX. [mac/](mac/README.md)
- **2026-11-13 · v1.2:** long replies spoken to the end; Flash-4bit for one 32 GB GPU. [Release notes](https://github.com/adventists-ai/sophon-realtime/releases/tag/v1.2.0)
- **2026-11-11 · v1.1: zero-shot voice cloning** from a few seconds of audio. [Demo](#zero-shot-voice-cloning)
- **2026-11-11 · E2E** becomes a full build on one GPU, first audio in about 0.25 s. [Details](#e2e)
- **2026-11-09 · Online demo and Live mode** (OpenAI GPT-Live compatible). [Live mode](#live-mode-openai-gpt-live-compatible)
- **2026-11-08 · v1.0:** first open-source release of Tag, Flash and E2E.

</details>

Every release, including fixes: [CHANGELOG](CHANGELOG.md) · [GitHub Releases](https://github.com/adventists-ai/sophon-realtime/releases)

## What you can do with it

- **Talk to it in your language**: Chinese and English, plus Italian, German, Spanish, French, Portuguese and Japanese. [Languages](#languages)
- **Give it your own backend**: it keeps talking while your system looks things up or takes actions, then says the result; drop-in for OpenAI GPT-Live. [Live mode](#live-mode-openai-gpt-live-compatible)
- **Give it any voice**: a few seconds of audio, no training. [Voice cloning](#zero-shot-voice-cloning)
- **Put it in your agent**: LiveKit, Pipecat, SillyTavern, or any OpenAI Realtime client. [Integrations](#integrations)
- **Make it yours**: fine-tune persona, tone and knowledge on one GPU. [Fine-tuning](#fine-tuning)
- **Try it without installing anything**: [in your browser](https://huggingface.co/spaces/adventists-ai/Sophon-Realtime), by phone at +1 650-547-4466, or through the [hosted API](https://api.adventists.ai/console/).

## Languages

Talk to it in your own language. Sophon-Realtime listens and answers in the language you speak.

| Language | Status |
|---|---|
| Chinese, English | Fully supported |
| Italian, German, Spanish, French, Portuguese | Ready for conversation: clear speech, 80–92% of basic questions answered correctly, multi-turn quality close to English |
| Japanese | Everyday conversation on the Flash builds (32B and 4B) and on 4B-E2E |
| Russian | Available on the Flash build |
| Korean and more | Coming soon |

<sub>Internal tests, November 2026: 15 languages × 20 spoken questions, plus multi-turn dialogues from Omnilingua-AudioMC in 8 languages (Portuguese not included). Japanese re-tested in December 2026 with 90 spoken questions on each build. Japanese is a priority language for us, and upcoming releases will keep improving it.</sub>

## Live mode (OpenAI GPT-Live compatible)

**What it is.** Live mode lets Sophon be the voice of an agent while your own system does the work. [`live/`](live/README.md) is a small gateway that speaks the OpenAI GPT-Live protocol in front of a 32B Tag or Flash engine, so an app written for GPT-Live switches to Sophon by changing only the URL and key. The same gateway also serves an OpenAI Realtime endpoint, for LiveKit and Pipecat agents.

**How it works.**

1. Sophon listens, decides when it is its turn and talks, as in a normal call.
2. When a request needs a lookup or an action (time, weather, news, memory, device control), it says a short line such as "Let me check that" and sends a `session.delegation.created` event with the task to **your** backend.
3. It keeps the conversation going while your backend works. The caller can still talk or interrupt.
4. Your backend replies with `session.commentary.append`, and Sophon says the result in its own words. `session.thinking.append` adds background context that is not read out.

```
your app (GPT-Live client) ──audio──▶ live gateway ──▶ Sophon engine (Tag / Flash)
                           ◀──voice──┘      │
your backend ◀── delegation.created ────────┘
             ──── commentary.append ──▶ Sophon speaks the result
```

Optionally, set `SOPHON_LIVE_BACKEND` to an OpenAI-compatible model and the gateway answers delegations itself: Sophon stays on the line and a larger model reasons and calls tools in the back office. With DeepSeek V4 Pro as the back office, Big Bench Audio rises from 81.2 to about 83.

**Try it.** Start a 32B engine as usual, then the gateway next to it (same Python environment, no extra install):

```bash
cd sophon-realtime/tag && GPU=0 PORT=8000 bash start.sh                  # or flash/
cd ../live && BUILD=tag PORT=8000 LIVE_PORT=8780 bash start_live.sh
```

- **In the browser:** open `http://HOST:8780/`. Talk into the microphone, ask for the weather or the time, and watch the delegation cards, the demo backend's answers and the protocol log.
- **Automated check:** `python live_test.py --url ws://HOST:8780/v1/live/sessions` plays 14 recorded questions (7 that should be delegated, 7 that should not) against a mock backend and prints what was delegated and the time to first audio. On one H100 both engines delegated and answered all 7 lookups; first audio is about 0.3–0.6 s for direct answers and 0.6–0.8 s when delegating.
- **Your own client:** connect to `ws://HOST:8780/v1/live/sessions` (GPT-Live) or `ws://HOST:8780/v1/realtime` (OpenAI Realtime, function calling).

Live mode needs a 32B build: the 4B builds do not delegate yet. Protocol coverage, keys, the `say` extension, framework examples and limits: [live/README.md](live/README.md).

## Zero-shot voice cloning

Give Sophon a few seconds of someone's voice and it talks to you in that voice, in real time. No fine-tuning, no restart, one GPU. Works in the Tag and Flash builds, and in E2E since 1.3.0.

https://github.com/user-attachments/assets/7f0627b0-fae4-4633-b412-88cb24942ab8

```bash
pip install -U "sophon-realtime[trt]"
sophon-realtime download --source modelscope   # or Hugging Face (default)
cp alice.wav model/voices/                      # 3-10 s, one speaker
sophon-realtime serve                           # then set "voice": "alice"
```

New, replaced and deleted voices take effect on the next request. Barge-in, backchannels and laughs still work in a cloned voice, and a voice cloned from one language can speak another. Everything stays on your server ([details](tag/README.md#zero-shot-voice-cloning)). The video also shows [Live mode](live/README.md): Sophon hands lookups (weather, news) to your own backend, keeps talking, then says the answer.

**Please only clone your own voice or voices you have permission to use. Do not use it to impersonate anyone or to deceive.**

<details>
<summary>Chinese-subtitled version</summary>

https://github.com/user-attachments/assets/74bd6096-b6fc-4433-a1d7-d3e967107193

</details>

## Integrations

- **[LiveKit Agents and Pipecat](docs/frameworks.md)**: Sophon-Realtime as the realtime model of your agent, in Realtime mode (`livekit-plugins-sophon`, or Pipecat's OpenAI Realtime service) or Live mode (GPT-Live with client delegation). Measured: the frameworks add about 0.05 s.
- **[SillyTavern](https://github.com/adventists-ai/sophon-sillytavern)**: full-duplex voice calls with your character. Install from SillyTavern → Extensions → Install extension; point it at your own Sophon-Realtime server or the API.

## Fine-tuning

Adapt the brain (persona, tone, domain knowledge, tool use) with LoRA in [ms-swift](https://github.com/modelscope/ms-swift): the 32B brain on one 80 GB GPU, the 4B brain on one 24 GB GPU (about 12 GB in training; merge on CPU). The voice, expressive sound tags and turn-taking are kept. See [finetune/](finetune/README.md).

## Quick start

**No GPU?** Use the hosted API: sign up at [api.adventists.ai/console](https://api.adventists.ai/console/) and get 3 hours of free voice chat (counted on Flash). It speaks the OpenAI Realtime protocol at `wss://api.adventists.ai/sophon/v1/realtime` (HTTP: `https://api.adventists.ai/sophon/v1`); set `model` to `sophon-realtime-tag`, `sophon-realtime-flash` or `sophon-realtime-e2e`. A complete Python example is in the [API docs](https://api.adventists.ai/console/docs).

**Quickest** (Tag build, one 80 GB GPU):

```bash
pip install "sophon-realtime[trt]"   # Python 3.12, Linux, CUDA 13; installs vLLM-Omni, the Tag plugin and TensorRT
sophon-realtime serve           # downloads Sophon-Realtime-32B-Tag (~42 GB) on first run, then serves on port 8000
```

> **Keep the `[trt]`.** Without TensorRT the voice runs in plain PyTorch and is about 3× slower under load (16 users: first audio ~2.4 s
> instead of ~0.75 s, with 1–1.5 s of stutter). `sophon-realtime serve` now warns at start-up when TensorRT is missing.

**4B on one 24 GB GPU** (Flash-4B, uses about 21 GB):

```bash
git clone https://github.com/adventists-ai/sophon-realtime && cd sophon-realtime/flash
bash install.sh
modelscope download --model AdventistsAI/Sophon-Realtime-4B-Flash --local_dir ./model   # or: hf download adventists-ai/Sophon-Realtime-4B-Flash --local-dir ./model
GPU=0 PORT=8000 bash start.sh   # sees the 4B model and picks its config
python client_example.py --wav my_question.wav --lang en --voice chelsie
```

**Mac** (Apple silicon, 36 GB+ unified memory recommended; runs locally with MLX; 16 GB Macs: the 4B build, `SIZE=4B bash mac/install.sh`):

```bash
cd sophon-realtime && bash mac/install.sh   # environment + Sophon-Realtime-32B-Flash-4bit-MLX (~24 GB)
~/sophon-mac/sophon --lang en               # talk through your microphone
```

Details: [mac/README.md](mac/README.md).

<details>
<summary>One-command scripts (Tag, Flash; isolated environment)</summary>

**Tag** (one 80 GB GPU):

```bash
git clone https://github.com/adventists-ai/sophon-realtime && cd sophon-realtime/tag
bash install.sh                 # venv + vLLM-Omni + plugin, downloads the weights (~45 GB)
GPU=0 PORT=8000 bash start.sh
python client_example.py --wav my_question.wav --lang en
```

**Flash** (one 80 GB GPU):

```bash
cd sophon-realtime/flash
bash install.sh
modelscope download --model AdventistsAI/Sophon-Realtime-32B-Flash --local_dir ./model   # or: hf download adventists-ai/Sophon-Realtime-32B-Flash --local-dir ./model
GPU=0 PORT=8000 bash start.sh
python client_example.py --wav my_question.wav --lang en --voice chelsie
```

Both serve `ws://HOST:PORT/v1/realtime` (full duplex, OpenAI-Realtime-style) and `POST /v1/chat/completions` (audio in, text + audio out). Details: [tag/README.md](tag/README.md) · [flash/README.md](flash/README.md).

</details>

## Builds

One brain, three ways to turn its reply into sound: **Tag** (the most expressive voice), **Flash** (the fastest, up to 40 users per GPU) and **E2E** (fast and expressive, our own engine). Each comes with a 32B brain (one 80 GB GPU) or a 4B brain (one 24–32 GB GPU, or a 16 GB Mac). Not sure? Start with Tag on a big GPU, or Flash-4B on a consumer GPU.

<details>
<summary>Compare the builds: Tag, Flash, E2E, 4B and smaller machines</summary>

### Three builds, one brain

All three builds share the same brain: one 32B model that listens to your voice, decides when you have finished, and writes the reply. They differ only in **how the reply becomes sound**.

| | **Tag** (recommended) | **Flash** | **E2E** |
|---|---|---|---|
| How it speaks | The brain writes the reply with sound tags (`[laughter]`, `[sigh]`, `<strong>…</strong>` …); an expressive speech model performs them | Same tagged reply, spoken by a lighter, faster speech model (one forward pass per 80 ms frame) | No speech-token model: a compact talker (about 350M parameters) reads the tagged reply as it is written and generates continuous voice vectors directly; a decoder turns them into sound |
| Best for | Expressive voice: companions, characters, demos | Speed and scale: customer service, in-car, many users per GPU | Expressive voice with the fastest first audio; our own engine, easy to modify |
| Non-verbal sounds (NVV-SuperBench, en / zh) | **0.80 / 0.86** | 0.63 / 0.77 | 0.75 / 0.85 |
| First audio, one user | ~0.45 s | **0.22 s** | **~0.25 s** |
| Users per 80 GB GPU (recommended) | 16 | **40** | 16 |
| Zero-shot voice cloning | **yes**, from a 3–10 s clip ([how](tag/README.md#zero-shot-voice-cloning)) | **yes**, from a 3–10 s clip ([how](flash/README.md#zero-shot-voice-cloning)) | **yes**, from a 5–12 s clip ([how](e2e/README.md#zero-shot-voice-cloning-new-in-130)) |
| GPUs | **1** × 80 GB | **1** × 80 GB | **1** × 80 GB |
| Serving | vLLM-Omni, one command | vLLM-Omni, one command | own engine or vLLM-Omni, one command |
| Weights | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-v1) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Tag) | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-32B-Flash) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Flash) | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-32B-E2E) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-E2E) |
| Code | [`tag/`](tag/README.md) | [`flash/`](flash/README.md) | own engine: [`docs/deploy.md`](docs/deploy.md) · vLLM-Omni: [`e2e/`](e2e/README.md) |

**Which one?** Start with **Tag** if you want the voice to act. Pick **Flash** if the number of users per GPU matters most. Pick **E2E** for the fastest first audio with a voice that still laughs and sighs. Tag and Flash share the same APIs, so you can switch later; E2E runs on its own engine or, since 1.1.4, on vLLM-Omni with the same APIs as Tag and Flash.

#### 4B builds

The same three builds with a 4B brain ([DuplexJev-4B-Para](https://huggingface.co/adventists-ai/DuplexJev-4B-Para) with a tag-writing adapter), for one consumer GPU. The speech stages and voices are the same as in the 32B builds; there is no image input.

| | **Tag-4B** | **Flash-4B** | **E2E-4B** |
|---|---|---|---|
| GPU | one 32 GB (uses ~27 GB) | one 24 GB (uses ~21 GB) | one 32 GB (uses ~31 GB) |
| Full-Duplex-Bench v1.0 (4-task avg; 32B: 97.3) | 98.2 | 96.3 | 98.6 |
| First audio, one user (RTX PRO 6000) | 0.40 s | 0.21 s | 0.31 s |
| Install | `SIZE=4B bash install.sh` | `bash install.sh` + [weights](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Flash) | `SIZE=4B bash install.sh` |
| Weights | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Tag) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Tag) | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Flash) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Flash) | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-E2E) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-E2E) |

The 4B brain keeps the conversation skills (turn-taking, back-channels, barge-in, sound tags at the same rate as the reference data) but knows and reasons much less: VoiceBench 62.4 (32B: 82.8), Big Bench Audio 44.3% (32B: 81.8%). Use it for local demos, companions and characters, and turn-taking research; use 32B or the [hosted API](https://api.adventists.ai/console/) when answers must be right. **The 4B builds do not support tool calling** (it answers instead of calling the tool; see [#20](https://github.com/adventists-ai/sophon-realtime/issues/20)); for tools and Live mode delegation, use a 32B build. `start.sh` sees a 4B model and picks its config.

##### Smaller machines

| | **Tag-4B-W4** | **Mac 4B** (Flash-4B on MLX) |
|---|---|---|
| Runs on | one 24 GB GPU (RTX 4090 / 3090 class; uses ~21 GB) | an Apple silicon Mac with 16 GB or more (uses ~11 GB) |
| What changes | the brain's language model in 4 bits (GPTQ W4A16); speech, sound tags and speed as Tag-4B | the brain's language model in 8 bits; starts speaking 0.3–0.5 s after you stop (M4 Max) |
| Install | `SIZE=4B-W4 bash install.sh` in `tag/` | `SIZE=4B bash mac/install.sh` |
| Weights | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Tag-W4) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Tag-W4) | [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Flash-MLX) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Flash-MLX) |

Both were measured with memory held to the target (an H100 with the 24 GB budget; an M4 Max with MLX capped at what a 16 GB Mac gives the GPU), not yet on a physical 24 GB card or 16 GB Mac: reports are welcome. Comparisons with the full-precision builds are on the model cards.

### E2E

The E2E build has no speech-token model in the middle. A compact talker (about 350M parameters) reads the brain's tagged reply while it is still being written and generates a stream of continuous voice vectors, about 6.5 frames per second; a 2-step decoder and a vocoder turn them into 24 kHz audio. Laughs, coughs, sighs, breaths and stressed words are produced by the talker itself, as part of the same stream. Everything runs on **one 80 GB GPU** with our own engine: [docs/deploy.md](docs/deploy.md). Weights: [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-32B-E2E) · [ModelScope](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-E2E).

Measured from a fresh install on one H100: first audio for one user in about 0.25 s; 16 users arriving within 10 s get first audio in 0.44 s (median) / 0.56 s (P90) with no reply falling behind playback. NVV-SuperBench: 0.75 (English) / 0.85 (Chinese). Full table in [docs/deploy.md](docs/deploy.md#performance-one-h100-80-gb-measured-from-a-fresh-install). This build speaks Chinese and English with one built-in voice; for voice cloning or more languages use Tag or Flash.

E2E can be served in two ways, with the same weights and the same voice: by our own engine ([docs/deploy.md](docs/deploy.md), the numbers above), or as one vLLM-Omni model like Tag and Flash ([e2e/](e2e/README.md): `/v1/realtime` and `/v1/chat/completions`; first audio about 0.3 s for one user and 0.35 s (median) for 16). Both are measured on an H100. The E2E voice stages run about 2× slower on an RTX PRO 6000 (about 4–8 users per GPU); on such cards use Tag or Flash if you need more users per GPU.

</details>

## How it works

- **Listens continuously.** At each pause, the same model decides in a single token whether you've finished, are still talking, are back-channeling or are thinking.
- **Drafts early, speaks on time.** A reply is drafted from your first pause and released the moment the model decides it's its turn. If you keep talking, the draft is dropped before you hear it.
- **Writes how to say it, not just what.** The brain marks where to laugh, sigh, breathe, cough or stress a word. Tag and Flash perform these marks; they are never read aloud.
- **Barge-in.** When you interrupt, it stops and keeps only the part you actually heard in the conversation history.

## From the same team

- **[DuplexJev](https://github.com/adventists-ai/duplexjev)**: one forward pass of a speech LLM answers every decision a voice agent needs (turn end, interruption, emotion, stress), in 92 ms.

## License

[Apache-2.0](LICENSE) for code and weights. See each build's `NOTICE` for third-party components.

<p align="center"><sub>Sophon series · by <a href="https://github.com/adventists-ai">Adventists AI</a></sub></p>
