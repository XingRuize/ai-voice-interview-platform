<p align="center">
  <img src="docs/assets/banner_v1_zh.png" alt="智子实时语音 Sophon-Realtime v1：听得懂语气，也说得出语气" width="880">
</p>

<p align="center">
  <a href="README.md">English</a> &nbsp;|&nbsp; <b>中文</b>
</p>

<h1 align="center">听得懂语气，也说得出语气</h1>

<p align="center">
  <b>智子实时语音 Sophon-Realtime v1 是一个开源全双工语音模型系列：你说话时它一直在听，听得出你<i>怎么</i>说；回答时，该笑就笑，该叹气就叹气，该换气就换气。</b>
</p>

<p align="center">
  <b>先试 4B：</b>一张 24 GB 显卡或 16 GB 内存的 Mac 就能跑，话轮在开源模型里第一，还能自己微调。<br>
  <a href="https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Flash">Sophon-Realtime-4B-Flash</a> · <a href="finetune/README_CN.md#7-4b-版sophon-realtime-4b-tag---flash---e2e">微调指南</a> · <a href="https://www.modelscope.cn/studios/AdventistsAI/Sophon-Realtime">在线体验</a>
</p>

<p align="center">
  <a href="https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Tag"><img src="https://img.shields.io/badge/Tag-%E9%AD%94%E6%90%AD-624aff" alt="Tag 魔搭"></a>
  <a href="https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Flash"><img src="https://img.shields.io/badge/Flash-%E9%AD%94%E6%90%AD-624aff" alt="Flash 魔搭"></a>
  <a href="https://huggingface.co/adventists-ai/Sophon-Realtime-v1"><img src="https://img.shields.io/badge/%F0%9F%A4%97%20Tag-Hugging%20Face-yellow" alt="Tag Hugging Face"></a>
  <a href="https://huggingface.co/adventists-ai/Sophon-Realtime-32B-Flash"><img src="https://img.shields.io/badge/%F0%9F%A4%97%20Flash-Hugging%20Face-yellow" alt="Flash Hugging Face"></a>
  <a href="https://www.modelscope.cn/studios/AdventistsAI/Sophon-Realtime"><img src="https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E4%BD%93%E9%AA%8C-%E9%AD%94%E6%90%AD%E5%88%9B%E7%A9%BA%E9%97%B4-22D3A6" alt="在线体验"></a>
  <a href="https://huggingface.co/spaces/adventists-ai/Sophon-Realtime"><img src="https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E4%BD%93%E9%AA%8C-Hugging%20Face-22D3A6" alt="在线体验 Hugging Face"></a>
  <a href="tel:+16505474466"><img src="https://img.shields.io/badge/%F0%9F%93%9E%20%E6%89%93%E7%94%B5%E8%AF%9D-%2B1%20650--547--4466-22D3A6" alt="打电话：+1 650-547-4466"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache-2.0"></a>
</p>

## 演示

和智子实时语音的真实对话录屏，未剪辑、未加速。记得打开声音。

https://github.com/user-attachments/assets/1d9442ef-84b0-45a3-acd4-2d05a9562397

<details>
<summary>英文演示</summary>

https://github.com/user-attachments/assets/4d6c74f5-3bbf-4dc2-8b11-f90ff85de4a2

</details>

## 亮点

- **VoiceBench 82.8、Big Bench Audio 81.8%：开源全双工里最强的「大脑」。** 两项都是开源全双工模型第一，VoiceBench 与 GPT-4o-mini-Audio 持平。三个版本共用这个大脑。
- **副语言理解 48.6，综合第一：听得懂语气。** 在 LISTEN、StressTest、MSPB 公开基准上高于 Gemini 3.8 Flash（46.9）和 Qwen3-Omni（44.6）。它直接从声音里听出情绪、重音、反讽、笑声和叹气。它的耳朵是我们开源的语音决策模型 [DuplexJev](https://github.com/adventists-ai/duplexjev/blob/main/README_CN.md)。
- **NVV-SuperBench：Tag 版中文 0.86、英文 0.80，说得出语气。** 什么时候笑、叹气、换气、清嗓子，由模型根据对话自己决定；声音把这些标记演出来，不会把标签念出来。
- **会说你的语言：中文、英文和五种欧洲语言，更多语言陆续加入。** 意大利语、德语、西班牙语、法语、葡萄牙语开箱即用，日语可用 Flash 版和 4B-E2E，俄语可用 Flash 版，韩语是下一个。详见[多语言](#多语言)。
- **Full-Duplex-Bench v1.0 话轮：32B 97.3、4B 各版本 96.3–98.6，开源模型第一，和闭源 GPT-Realtime（96.0）持平。** 你停顿时它等着，该它说时及时接上，你插话它马上停（PersonaPlex 68.7、Haru-4B 64.7、Moshi 49.4）。4B 版一张消费级显卡或一台 Mac 就能跑。
- **快，而且比刚发布时更快：Flash 版首包约 0.22 秒，E2E 版约 0.25 秒。** 你说话的全程它都在听，回复边听边起草；你插话，它马上停下，回答你的新问题。负载高时也快：一张卡 40 路并发，Flash 版首包仍约 0.33 秒。
- **Full-Duplex-Bench v3 工具调用 Pass@1 48%，高于 Grok（43%）；接话成功率 100%：能干活。** 支持 [Live 模式](live/README_CN.md)，可以和后端大模型联合工作；兼容 OpenAI GPT-Live 的接口格式。每句回答都有文字记录，可以审计。
- **三个版本都只要一张 80 GB 显卡、一条命令。** Tag 和 Flash 基于 vLLM-Omni 部署；单卡建议并发 Tag、E2E 16 路，Flash 40 路。原生支持正在并入 vLLM-Omni 官方仓库（[#11149](https://github.com/vllm-project/vllm-omni/pull/11149)，评审中），我们实测速度持平或更快。代码和权重都是 Apache-2.0，可以商用。

<p align="center">
  <img src="docs/assets/bench/fdb1_turn_zh.png" width="49%" alt="Full-Duplex-Bench v1.0 话轮，开源模型">
  <img src="docs/assets/bench/voicebench_zh.png" width="49%" alt="VoiceBench 总分，全双工模型">
</p>
<p align="center">
  <img src="docs/assets/bench/bba_zh.png" width="49%" alt="Big Bench Audio">
  <img src="docs/assets/bench/fdb3_zh.png" width="49%" alt="Full-Duplex-Bench v3 工具调用 Pass@1">
</p>
<p align="center">
  <img src="docs/assets/bench/paraling_zh.png" width="49%" alt="副语言理解，公开基准合计">
</p>
<p align="center">
  <img src="docs/assets/bench/nvv3_zh.png" width="98%" alt="NVV-SuperBench，三个版本的非语言声音">
</p>

<sub>除注明外均为自测。Full-Duplex-Bench v1.0：两组停顿处理、顺畅接话、用户打断四项平均，官方脚本，按官方计分只计测试时间窗内的语音（2026-11-27 起；之前我们的计分把时间窗之后说的词也算进去，分数偏低，例如 32B 94.0、4B-Tag 94.3）；Haru-4B 用其自带服务和默认角色卡自测，其他模型取 FDB 官方表。VoiceBench：官方评测脚本，gpt-4o-mini 裁判；AlpacaEval 用标准 199 题子集。Big Bench Audio：GPT-4.1 对语音回答的转写打分，其他模型数据来自 Artificial Analysis。Full-Duplex-Bench v3：多次运行取最好，其他系统数据来自 FDB v3 论文（2026 年 4 月）。副语言理解：所有模型同样的提示词和选项轮换。NVV-SuperBench：官方题目与指标，每类每种语言 50 条，Gemini 3 Flash 裁判；三个版本念同一批带标签的回复文字，同用 Chelsie 音色。延迟和并发：单张 H100 80 GB，用户在 10 秒内陆续接入。</sub>

## 最新进展

- **2026-12-01 · 同一场考试，四个开源模型**：4B 在每项测试上都领先 Haru-4B、PersonaPlex-7B、Moshi。[结果](bench/compare_4b/README.md)
- **2026-11-30 · 打电话体验**：+1 650-547-4466，拨通就能聊。
- **2026-11-30 · 接入 LiveKit、Pipecat**：当智能体的语音，框架只多约 0.05 秒。[教程](docs/frameworks_CN.md)
- **2026-11-29 · 4B 可以微调**，单卡约 12 GB。[微调指南](finetune/README_CN.md#7-4b-版sophon-realtime-4b-tag---flash---e2e)
- **2026-11-24 · 浏览器里直接聊**，不用显卡、不用注册。[Hugging Face Space](https://huggingface.co/spaces/adventists-ai/Sophon-Realtime)

<details><summary>更早的进展</summary>

- **2026-11-19 · 酒馆（SillyTavern）插件**：和角色实时通话。[sophon-sillytavern](https://github.com/adventists-ai/sophon-sillytavern)
- **2026-11-18 · v1.5**：4B 上 24 GB 显卡（4 位）和 16 GB 的 Mac。[详情](#更小的机器)
- **2026-11-16 · v1.4：Sophon-Realtime 4B 版**，Tag、Flash、E2E 一张消费级显卡就能跑。[详情](#4b-版)
- **2026-11-14 · 在线 API**，兼容 OpenAI Realtime，送 3 小时免费对话。[控制台](https://api.adventists.cn/console/)
- **2026-11-13 · Mac 版**：Apple 芯片上用 MLX 本地运行。[mac/](mac/README_CN.md)
- **2026-11-13 · v1.2**：长回复完整说完；Flash-4bit 一张 32 GB 显卡就能跑。[发布说明](https://github.com/adventists-ai/sophon-realtime/releases/tag/v1.2.0)
- **2026-11-11 · v1.1：零样本声音克隆**，几秒录音即可。[演示](#零样本声音克隆)
- **2026-11-11 · E2E 成为正式版本**，单卡运行，首包约 0.25 秒。[详情](#e2e)
- **2026-11-09 · 在线体验和 Live 模式上线**（兼容 OpenAI GPT-Live）。[Live 模式](#live-模式兼容-openai-gpt-live)
- **2026-11-08 · v1.0**：Tag、Flash、E2E 首次开源发布。

</details>

每个版本（包括修复版）的详细改动：[更新记录](CHANGELOG.md) · [GitHub Releases](https://github.com/adventists-ai/sophon-realtime/releases)

## 能做什么

- **用你的语言聊**：中文、英文，以及意大利语、德语、西班牙语、法语、葡萄牙语和日语。[多语言](#多语言)
- **接上你自己的后端**：你的系统去查资料、办事时，它继续陪用户聊，拿到结果再说出来；可直接替换 OpenAI GPT-Live。[Live 模式](#live-模式兼容-openai-gpt-live)
- **换成任何声音**：几秒钟录音，不用训练。[声音克隆](#零样本声音克隆)
- **放进你的智能体**：LiveKit、Pipecat、SillyTavern，或任何 OpenAI Realtime 客户端。[生态集成](#生态集成)
- **调成你自己的**：一张显卡微调人设、语气和知识。[微调](#微调)
- **不用安装就能试**：[浏览器里](https://www.modelscope.cn/studios/AdventistsAI/Sophon-Realtime)直接聊、打电话 +1 650-547-4466，或用[在线 API](https://api.adventists.cn/console/)。

## 多语言

用你自己的语言和它聊。智子实时语音会用你说的语言回答。

| 语言 | 状态 |
|---|---|
| 中文、英文 | 完整支持 |
| 意大利语、德语、西班牙语、法语、葡萄牙语 | 可直接对话：发音清晰，基础问答正确率 80%–92%，多轮对话接近英语水平 |
| 日语 | 日常对话可用：Flash 版（32B、4B）和 4B-E2E |
| 俄语 | Flash 版可用 |
| 韩语等 | 即将支持 |

<sub>内部测试，2026 年 11 月：15 种语言各 20 道口语问题，另用 Omnilingua-AudioMC 测了 8 种语言的多轮对话（不含葡萄牙语）。2026 年 12 月日语复测：每个版本 90 道口语问题。日语是我们重点投入的语言，后续版本会持续加强。</sub>

## Live 模式（兼容 OpenAI GPT-Live）

**是什么。** Live 模式让智子当智能体的「嘴和耳朵」，真正干活的是你自己的系统。[`live/`](live/README_CN.md) 是一个小网关：对外说 OpenAI GPT-Live 协议，后面接 32B 的 Tag 或 Flash 引擎。按 GPT-Live 写的应用，只要换地址和 key 就能切到智子。同一个网关还提供 OpenAI Realtime 接口，给 LiveKit、Pipecat 智能体用。

**怎么工作。**

1. 智子照常听、判断什么时候轮到自己、接话。
2. 遇到要查询或办事的请求（时间、天气、新闻、记忆、设备控制），它先说一句「我帮你查一下」，用 `session.delegation.created` 事件把任务交给**你的**后端。
3. 后端处理期间，它继续陪用户聊，用户照样可以说话、打断。
4. 后端用 `session.commentary.append` 回结果，智子用自己的话说出来；`session.thinking.append` 可以补充背景信息，不会被念出来。

```
你的应用（GPT-Live 客户端）──语音──▶ Live 网关 ──▶ 智子引擎（Tag / Flash）
                           ◀──声音──┘      │
你的后端 ◀── delegation.created ───────────┘
         ──── commentary.append ──▶ 智子把结果说出来
```

也可以设 `SOPHON_LIVE_BACKEND` 指向一个 OpenAI 兼容的模型，由网关自己处理委派：智子负责通话，后台的大模型负责推理和调工具。后台用 DeepSeek V4 Pro 时，Big Bench Audio 从 81.2 升到约 83。

**怎么试。** 先照常启动 32B 引擎，再在旁边启动网关（同一个 Python 环境，不用另外安装）：

```bash
cd sophon-realtime/tag && GPU=0 PORT=8000 bash start.sh                  # 或 flash/
cd ../live && BUILD=tag PORT=8000 LIVE_PORT=8780 bash start_live.sh
```

- **浏览器：** 打开 `http://HOST:8780/`，对着麦克风问天气、问时间，就能看到委派卡片、演示后端的回答和协议事件日志。
- **自动测试：** `python live_test.py --url ws://HOST:8780/v1/live/sessions` 会播放 14 条录好的问题（7 条应该委派、7 条不该委派），用模拟后端回答，打印每条是否委派和首包时间。单张 H100 上两个引擎 7 条查询都委派并答对；直接回答首包约 0.3–0.6 秒，委派时约 0.6–0.8 秒。
- **接自己的客户端：** 连 `ws://HOST:8780/v1/live/sessions`（GPT-Live）或 `ws://HOST:8780/v1/realtime`（OpenAI Realtime，函数调用）。

Live 模式要用 32B 版，4B 版暂不支持委派。协议覆盖范围、key、`say` 扩展、框架示例和已知局限见 [live/README_CN.md](live/README_CN.md)。

## 零样本声音克隆

给智子几秒钟的录音，它就用这个声音和你实时对话。无需微调，无需重启，一张卡。Tag 版和 Flash 版均已支持，E2E 版 1.3.0 起也支持。

https://github.com/user-attachments/assets/74bd6096-b6fc-4433-a1d7-d3e967107193

```bash
pip install -U "sophon-realtime[trt]"
sophon-realtime download --source modelscope
cp alice.wav model/voices/                      # 3–10 秒，单人录音
sophon-realtime serve                           # 然后设置 "voice": "alice"
```

新增、替换、删除声音都在下一次请求生效。克隆的声音照样能被打断、会附和、会笑；用一种语言的录音克隆的声音，也能说另一种语言。录音只留在你自己的服务器上（[详细说明](tag/README_CN.md)）。视频里还演示了 [Live 模式](live/README.md)：查天气、查新闻这类请求交给你自己的后端，智子一边继续聊，拿到结果后再说出来。

**请只克隆自己的声音，或已获得声音主人许可的声音；不得用于冒充他人或欺诈。**

<details>
<summary>英文原版</summary>

https://github.com/user-attachments/assets/7f0627b0-fae4-4633-b412-88cb24942ab8

</details>

## 生态集成

- **[LiveKit Agents 和 Pipecat](docs/frameworks_CN.md)**：把 Sophon-Realtime 作为智能体的实时模型，Realtime 模式（`livekit-plugins-sophon`，或 Pipecat 的 OpenAI Realtime 服务）和 Live 模式（GPT-Live 客户端委派）都可以。实测框架只多约 0.05 秒。
- **[酒馆 SillyTavern](https://github.com/adventists-ai/sophon-sillytavern)**：和角色全双工语音通话。在酒馆 → 扩展 → 安装扩展里安装，连接自己的 Sophon-Realtime 服务器或 API。

## 微调

可以用 [ms-swift](https://github.com/modelscope/ms-swift) 以 LoRA 方式调整大脑（人设、语气、领域知识、工具调用）：32B 用一张 80 GB 显卡，4B 用一张 24 GB 显卡（训练约占 12 GB，CPU 上合并）；声音、声音标签和接话能力都会保留。详见 [finetune/](finetune/README_CN.md)。

## 快速上手

**没有显卡？** 直接用在线 API：在 [api.adventists.cn/console](https://api.adventists.cn/console/)（海外用 [api.adventists.ai/console](https://api.adventists.ai/console/)）注册，送 3 小时免费对话（按 Flash 计）。接口兼容 OpenAI Realtime 协议，地址 `wss://api.adventists.cn/sophon/v1/realtime`（HTTP：`https://api.adventists.cn/sophon/v1`），`model` 填 `sophon-realtime-tag`、`sophon-realtime-flash` 或 `sophon-realtime-e2e`。完整的 Python 示例见[接口文档](https://api.adventists.cn/console/docs)。

**最快**（Tag 版，一张 80 GB 显卡）：

```bash
pip install "sophon-realtime[trt]"   # Python 3.12、Linux、CUDA 13；会装好 vLLM-Omni、Tag 插件和 TensorRT
sophon-realtime serve           # 首次运行自动下载 Sophon-Realtime-32B-Tag（约 42 GB），然后在 8000 端口提供服务
```

> **一定要带 `[trt]`。** 没有 TensorRT 时说话段走纯 PyTorch，高并发下慢约 3 倍（16 路：首包约 2.4 秒，而不是约 0.75 秒，还会卡顿 1–1.5 秒）。
> 现在 `sophon-realtime serve` 启动时如果没装 TensorRT 会给出警告。

**4B 版，一张 24 GB 显卡**（Flash-4B，占用约 21 GB）：

```bash
git clone https://github.com/adventists-ai/sophon-realtime && cd sophon-realtime/flash
bash install.sh
modelscope download --model AdventistsAI/Sophon-Realtime-4B-Flash --local_dir ./model
GPU=0 PORT=8000 bash start.sh   # 识别到 4B 模型会自动选它的配置
python client_example.py --wav my_question.wav --lang zh --voice chelsie
```

**Mac**（Apple 芯片，推荐 36 GB 及以上统一内存；用 MLX 本地运行；16 GB 的 Mac 用 4B 版：`SIZE=4B bash mac/install.sh`）：

```bash
cd sophon-realtime && bash mac/install.sh   # 安装环境并下载 Sophon-Realtime-32B-Flash-4bit-MLX（约 24 GB，国内自动走魔搭）
~/sophon-mac/sophon                         # 对着麦克风说话
```

详见 [mac/README_CN.md](mac/README_CN.md)。

<details>
<summary>一键脚本（Tag、Flash；独立虚拟环境）</summary>

**Tag**（一张 80 GB 显卡）：

```bash
git clone https://github.com/adventists-ai/sophon-realtime && cd sophon-realtime/tag
bash install.sh                 # 建环境、装 vLLM-Omni 和插件、下载权重（约 45 GB）
GPU=0 PORT=8000 bash start.sh
python client_example.py --wav my_question.wav --lang zh
```

**Flash**（一张 80 GB 显卡）：

```bash
cd sophon-realtime/flash
bash install.sh
modelscope download --model AdventistsAI/Sophon-Realtime-32B-Flash --local_dir ./model
GPU=0 PORT=8000 bash start.sh
python client_example.py --wav my_question.wav --lang zh --voice chelsie
```

两者都提供 `ws://HOST:PORT/v1/realtime`（全双工，OpenAI Realtime 风格）和 `POST /v1/chat/completions`（语音进，文字 + 语音出）。详见 [tag/README_CN.md](tag/README_CN.md) · [flash/README_CN.md](flash/README_CN.md)。

</details>

## 版本

同一个大脑，三种把回复变成声音的方式：**Tag**（声音最有表现力）、**Flash**（最快，单卡最多 40 路）、**E2E**（又快又有表现力，自研引擎）。每种都有 32B 大脑（一张 80 GB 显卡）和 4B 大脑（一张 24–32 GB 显卡，或 16 GB 的 Mac）。拿不准就这样选：大显卡用 Tag，消费级显卡用 Flash-4B。

<details>
<summary>版本对比：Tag、Flash、E2E、4B 和更小的机器</summary>

### 三个版本，同一个大脑

三个版本的大脑完全相同：同一个 32B 模型负责听你说话、判断你说完没有、写出回复。区别只在于**回复怎么变成声音**。

| | **Tag**（推荐） | **Flash** | **E2E** |
|---|---|---|---|
| 怎么出声 | 大脑写出带声音标签的回复（`[laughter]`、`[sigh]`、`<strong>…</strong>` 等），由一个擅长表演的语音模型演出来 | 同样是带标签的回复，交给更轻、更快的语音模型来说（每 80 ms 一帧，一次前向） | 不经过语音 token：一个小巧的说话头（约 3.5 亿参数）边读带标签的回复，边直接生成连续的声音向量，再由解码器还原成声音 |
| 适合 | 表现力优先：陪伴、角色、演示 | 速度和并发优先：客服、车机、一张卡服务很多人 | 既要表现力、又要最快的首包；自研引擎，方便改动 |
| 非语言声音（NVV-SuperBench，英 / 中） | **0.80 / 0.86** | 0.63 / 0.77 | 0.75 / 0.85 |
| 单路首包 | 约 0.45 s | **0.22 s** | **约 0.25 s** |
| 每张 80 GB 卡建议并发 | 16 路 | **40 路** | 16 路 |
| 零样本音色克隆 | **支持**，3–10 秒参考音（[用法](tag/README_CN.md#零样本音色克隆)） | **支持**，3–10 秒参考音（[用法](flash/README_CN.md#零样本音色克隆)） | **支持**，5–12 秒参考音（[用法](e2e/README_CN.md#零样本音色克隆130-新增)） |
| 显卡 | **1** × 80 GB | **1** × 80 GB | **1** × 80 GB |
| 部署 | vLLM-Omni，一条命令 | vLLM-Omni，一条命令 | 自研引擎或 vLLM-Omni，一条命令 |
| 权重 | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Tag) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-v1) | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-Flash) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-32B-Flash) | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-E2E) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-32B-E2E) |
| 代码 | [`tag/`](tag/README_CN.md) | [`flash/`](flash/README_CN.md) | 自研引擎：[`docs/deploy_CN.md`](docs/deploy_CN.md) · vLLM-Omni：[`e2e/`](e2e/README_CN.md) |

**怎么选？** 想让声音"会演"，先用 **Tag**；最看重单卡能接多少人，用 **Flash**；想要最快的首包、同时保留会笑会叹气的表现力，用 **E2E**。Tag 和 Flash 接口相同，之后可以随时切换；E2E 用自研引擎，1.1.4 起也可以用 vLLM-Omni 部署（接口与 Tag、Flash 相同）。

#### 4B 版

同样三个版本，换上 4B 大脑（[DuplexJev-4B-Para](https://www.modelscope.cn/models/AdventistsAI/DuplexJev-4B-Para) 加写标签的适配器），一张消费级显卡就能跑。发声部分和音色与 32B 版相同；不收图片。

| | **Tag-4B** | **Flash-4B** | **E2E-4B** |
|---|---|---|---|
| 显卡 | 一张 32 GB（占用约 27 GB） | 一张 24 GB（占用约 21 GB） | 一张 32 GB（占用约 31 GB） |
| Full-Duplex-Bench v1.0（4 项平均；32B：97.3） | 98.2 | 96.3 | 98.6 |
| 单路首包（RTX PRO 6000） | 0.40 秒 | 0.21 秒 | 0.31 秒 |
| 安装 | `SIZE=4B bash install.sh` | `bash install.sh` + [权重](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Flash) | `SIZE=4B bash install.sh` |
| 权重 | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Tag) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Tag) | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Flash) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Flash) | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-E2E) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-E2E) |

4B 大脑保留了对话能力（接话、附和、被打断就停、声音标签比例和标准答案一样），但知识和推理弱很多：VoiceBench 62.4（32B：82.8），Big Bench Audio 44.3%（32B：81.8%）。适合本地演示、陪伴和角色对话、话轮研究；需要回答准确时用 32B 版或[在线 API](https://api.adventists.cn/console/)。**4B 版目前不支持工具调用**（该调工具时它不会调用，见 [#20](https://github.com/adventists-ai/sophon-realtime/issues/20)）；要用工具或 Live 模式的委派，请用 32B 版。`start.sh` 识别到 4B 模型会自动选它的配置。

##### 更小的机器

| | **Tag-4B-W4** | **Mac 4B 版**（Flash-4B 的 MLX 版） |
|---|---|---|
| 硬件 | 一张 24 GB 显卡（4090 / 3090 一档，占用约 21 GB） | 16 GB 及以上内存的 Apple 芯片 Mac（占用约 11 GB） |
| 改了什么 | 大脑的语言模型用 4 位（GPTQ W4A16）；语音、声音标签和速度与 Tag-4B 相同 | 大脑的语言模型用 8 位；你说完 0.3–0.5 秒开口（M4 Max） |
| 安装 | 在 `tag/` 里 `SIZE=4B-W4 bash install.sh` | `SIZE=4B bash mac/install.sh` |
| 权重 | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Tag-W4) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Tag-W4) | [魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-4B-Flash-MLX) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-4B-Flash-MLX) |

两者都是把显存 / 内存限制在目标机器的大小下测得的（H100 按 24 GB 预算；M4 Max 把 MLX 限制在 16 GB Mac 给 GPU 的量），还没在真实的 24 GB 显卡和 16 GB Mac 上测过，欢迎反馈。与全精度版的对比见模型卡。

### E2E

E2E 版中间不经过语音 token。一个小巧的说话头（约 3.5 亿参数）在大脑还在写回复的时候就开始读，边读边生成连续的声音向量（每秒约 6.5 帧），再由 2 步解码器和声码器还原成 24 kHz 音频。笑、咳嗽、叹气、呼吸和重读都由说话头自己在同一条流里发出来。整套系统跑在**一张 80 GB 显卡**上，使用我们的自研引擎：[docs/deploy_CN.md](docs/deploy_CN.md)。权重：[魔搭](https://www.modelscope.cn/models/AdventistsAI/Sophon-Realtime-32B-E2E) · [HF](https://huggingface.co/adventists-ai/Sophon-Realtime-32B-E2E)。

单张 H100 上全新安装后的实测：单路首包约 0.25 秒；16 路用户在 10 秒内陆续到达时，首包中位数 0.44 秒、P90 0.56 秒，没有回复出现播放落后。NVV-SuperBench：英文 0.75 / 中文 0.85。完整表格见 [docs/deploy_CN.md](docs/deploy_CN.md)。这一版用一个内置音色说中文和英文；需要音色克隆或更多语言，请用 Tag 或 Flash。

E2E 版有两种部署方式，权重相同、声音相同：自研引擎（[docs/deploy_CN.md](docs/deploy_CN.md)，上面的数字），或者像 Tag、Flash 一样作为一个 vLLM-Omni 模型（[e2e/](e2e/README_CN.md)：提供 `/v1/realtime` 和 `/v1/chat/completions`；单路首包约 0.3 秒，16 路首包中位数 0.35 秒）。以上都是在 H100 上测的。E2E 的发声部分在 RTX PRO 6000 上慢约一倍（单卡约 4–8 路）；在这类显卡上需要更高并发时请用 Tag 或 Flash。

</details>

## 工作方式

- **一直在听。** 每次你停顿，同一个模型用一个 token 判断：你说完了、还在说、只是附和，还是在想。
- **提前起草，按时开口。** 你第一次停顿时它就开始起草，判定轮到自己时立刻说出来；如果你接着说，草稿在你听到之前就丢掉。
- **不只写说什么，还写怎么说。** 大脑会标出哪里该笑、叹气、换气、咳嗽、加重语气；Tag 和 Flash 把这些标记演出来，不会念出来。
- **可以随时打断。** 你一插话它就停下，对话历史里只保留你真正听到的那部分。

## 同一团队的其他项目

- **[DuplexJev](https://github.com/adventists-ai/duplexjev/blob/main/README_CN.md)**：语音大模型一次前向，回答语音智能体需要的所有判断（说完没、打断、情绪、重音），只要 92 毫秒。

## 许可

代码和权重均为 [Apache-2.0](LICENSE)。第三方组件见各版本目录下的 `NOTICE`。

<p align="center"><sub>智子系列 · <a href="https://github.com/adventists-ai">AI 降临派 Adventists AI</a></sub></p>
