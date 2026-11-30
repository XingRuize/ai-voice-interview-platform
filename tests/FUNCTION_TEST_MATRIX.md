# 函数与模块测试矩阵

本清单对应模块化后的 Python 后端、浏览器 ES Modules 和训练流水线。它只覆盖本仓库自行维护的代码；第三方 CosyVoice/FunASR、模型权重、真实参与者数据和外部服务本身不属于单元测试范围。ASR、TTS、Qwen、FFmpeg、Git 和下载接口在自动测试中使用替身对象，不联网、不加载真实模型，也不启动训练。

`tests/test_function_inventory.py` 会扫描下表列出的 Python 与 JavaScript 模块，核对导出函数集合，确认每个模块都出现在本文件中，并阻止 Python/JavaScript 循环依赖及业务模块反向导入 `web_app.py`。新增、删除或移动函数时，应同时更新实现、行为测试、库存清单和本文件。

## Python 运行时

| 模块 | 单一职责 | 主要入口 | 对应测试 |
| --- | --- | --- | --- |
| `interview_platform/config.py` | 从一个根目录加载设置、题库并构造不可变路径；不处理业务流程 | `load_json`、`build_paths`、`AppPaths` | `test_function_inventory.py` 核对接口；`test_web_app_core.py`、`test_web_app_http.py` 通过临时数据目录验证配置结果在存储和 HTTP 层的使用 |
| `interview_platform/diagnostics.py` | 串行写入最小化的本地运行日志 | `RuntimeLogger.__init__`、`RuntimeLogger.write`、`runtime_log` | `test_web_app_services.py` 验证日志目录创建、换行清理和写入；库存测试核对公开接口 |
| `interview_platform/session_store.py` | 会话 JSON/CSV 持久化、文件名清理、题库导航和对外会话投影；不调用模型或 HTTP | `now_iso`、`safe_part`、`session_path`、`load_session`、`save_session`、`questions_for`、`current_question`、`public_session` | `test_web_app_core.py` 覆盖读写、CSV、核心题/追问、演示题库和公开投影；`test_web_app_http.py` 覆盖通过接口保存与读取 |
| `interview_platform/dialogue.py` | Qwen 受控决策、固定追问模板、非诱导校验和规则回退 | `choose_followup_by_rules`、`DialogueModel.__init__`、`health`、`runtime_status`、`_chat_json`、`decide`、`live_cue` | `test_web_app_core.py` 覆盖规则追问；`test_web_app_services.py` 使用模拟 HTTP 响应覆盖健康检查、结构化决策、实时回应、异常和回退 |
| `interview_platform/interview_flow.py` | 与传输无关的访谈状态机：记录一轮回答、推进核心题、插入追问、结束和安全暂停 | `choose_next_turn`、`advance_session` | `test_web_app_core.py` 覆盖模型优先/规则回退、追问、进入下一题、问题适配、自然结束和风险词暂停 |
| `interview_platform/speech.py` | ASR/TTS 服务网关、固定倾听回应、回应元数据解码和回声文本清理 | `SpeechServices.__init__`、`health`、`transcribe`、`synthesize`、`decode_backchannels`、`remove_backchannel_echo` | `test_web_app_services.py` 覆盖服务调用和 WAV 输出；`test_web_app_core.py` 覆盖回应解码与文本清理；`test_web_app_http.py` 覆盖接口集成 |
| `interview_platform/session_service.py` | 会话创建、查询、正式/演示回答提交和后台列表；不读取 HTTP 请求或写 HTTP 响应 | `SessionService` 的 `create`、`get_public`、`get_raw`、`submit_answer`、`submit_demo_answer`、`list_sessions`、`path_for` | `test_web_app_http.py` 通过注入的临时服务覆盖创建、推进、筛选、详情与导出；`test_function_inventory.py` 锁定服务边界 |
| `interview_platform/audio_workflow.py` | FFmpeg 转码、问题/倾听语音缓存、实时片段和正式回答音频工作流 | `FFmpegAudioConverter`、`AudioWorkflow` | `test_web_app_http.py` 使用假转码器、ASR/TTS 和 Qwen 覆盖转码、缓存、清理、回声移除与幂等上传；`test_http_resilience.py` 覆盖重复上传 |
| `interview_platform/http_handler.py` | HTTP 输入输出、路由、静态文件和研究人员接口；业务工作委托给会话与音频服务 | `AppHandler` 的请求读取/响应、GET/POST 路由和小型委托方法 | `test_web_app_http.py` 用临时服务器覆盖正常、错误、清理、幂等和导出路径；`test_http_resilience.py` 覆盖断连、错误响应和重复上传 |
| `interview_platform/server.py` | 创建服务器和管理进程生命周期，不包含路由业务 | `create_server`、`run` | `test_web_app_http.py` 覆盖服务器入口；`test_function_inventory.py` 锁定公开函数 |
| `interview_platform/__init__.py` | 包边界和架构说明，不产生启动副作用 | 无函数 | 由 Python 导入、编译和全套后端测试共同验证 |
| `web_app.py` | 兼容入口：重导出旧 API，并在直接执行时调用 `run`；新代码不应在这里增加业务逻辑 | `run` 及各模块兼容导出 | 启动导入与服务器冒烟测试验证兼容入口；实际行为测试直接针对 `interview_platform/` 的所属模块 |

## 浏览器端 ES Modules

| 模块 | 单一职责 | 主要入口 | 对应测试 |
| --- | --- | --- | --- |
| `public/js/state.mjs` | 保存共享状态和稳定 DOM 根节点，不发请求、不决定流程 | `initialState`、`state`、`resetState` | `tests_js/modules.test.mjs` 的 core 测试验证复位与覆盖值；库存测试核对导出函数 |
| `public/js/core/api-client.mjs` | 请求 ID、超时、错误归一化和 API 调用 | `ApiRequestError`、`sleep`、`requestId`、`api` | `tests_js/modules.test.mjs` 覆盖成功、HTTP 错误、网络错误和 `file:` 打开方式 |
| `public/js/core/ui.mjs` | 无业务状态转换的提示、转义、健康状态和录音状态显示 | `toast`、`escapeHtml`、`checkHealth`、`setContinuousStatus` | `tests_js/modules.test.mjs` 覆盖 HTML 转义、服务状态和局部 DOM 更新 |
| `public/js/audio/media.mjs` | 浏览器麦克风授权、MediaRecorder 构造和音轨释放 | `preferredMimeType`、`requestMicrophone`、`ensureMicrophone`、`createRecorder`、`stopMicrophoneTracks` | `tests_js/modules.test.mjs` 通过 audio facade 覆盖授权、录音器和释放路径 |
| `public/js/audio/monitor.mjs` | RMS 音量监测、静音结束判断和监听资源清理 | `startListeningMonitor`、`stopListeningMonitor` | `tests_js/modules.test.mjs` 的 audio/semantic 测试覆盖监测启动、回调和清理 |
| `public/js/audio/semantic-cues.mjs` | 语义片段录制、实时回应请求、回应播放和清理 | `stopCueAudio`、`playBackchannel`、`startSemanticRecorder`、`stopSemanticRecorder`、`processSemanticWindow`、`requestSemanticCue` | `tests_js/modules.test.mjs` 覆盖片段、回应、重复抑制和停止路径 |
| `public/js/audio/upload.mjs` | 上传重试、待上传状态、ASR 结果提交和失败后的恢复界面 | `configureUploadCallbacks`、`uploadAudioWithRetry`、`uploadRecording`、`sendPendingRecording` | `tests_js/modules.test.mjs` 覆盖可重试与不可重试失败、待提交状态；后端幂等由 Python HTTP 测试补充 |
| `public/js/audio/continuous.mjs` | 连续访谈的一轮录音生命周期、AI 播放衔接、暂停与手动结束 | `discardCurrentRecording`、`configureContinuousTurn`、`startContinuousRecording`、`finishContinuousTurn`、`toggleContinuousPause` | `tests_js/modules.test.mjs` 覆盖开始、暂停、结束和资源状态 |
| `public/js/audio/manual.mjs` | 非连续模式的手动录音按钮和重录界面 | `toggleRecording`、`redo` | `tests_js/modules.test.mjs` 通过 audio facade 覆盖手动录音状态 |
| `public/js/audio/controller.mjs` | 对外音频 facade：组合上述小模块、注入上传回调并保持调用方接口稳定 | `configureAudioCallbacks`、`releaseMicrophone` 及显式重导出 | `tests_js/modules.test.mjs` 从此 facade 调用完整音频功能；`test_function_inventory.py` 核对真实实现模块和公开边界 |
| `public/js/interview/model.mjs` | 将会话数据转换为进度与消息 HTML，不修改共享状态 | `progressFor`、`messagesHtmlFor` | `tests_js/modules.test.mjs` 的纯投影测试覆盖进度、回答和问题消息 |
| `public/js/interview/view.mjs` | 参与者首页、同意页、正式访谈和完成页的纯 HTML 模板 | `homeTemplate`、`setupTemplate`、`interviewTemplate`、`completionTemplate` | `tests_js/modules.test.mjs` 通过 controller 渲染测试覆盖四类页面模板 |
| `public/js/interview/demo.mjs` | 演示会话、示例回答、演示页面与演示专用 API | `configureDemoCallbacks`、`demoAnswerFor`、`createDemoSession`、`renderDemoInterview`、`fillDemoAnswer`、`demoLiveCue`、`submitDemoAnswer` | `tests_js/modules.test.mjs` 的 demo 测试覆盖示例填写、实时回应和回答提交 |
| `public/js/interview/controller.mjs` | 参与者会话创建/恢复、正式访谈事件绑定、答案提交与完成页编排，并作为访谈 facade | `home`、`setup`、`createSession`、`continueSession`、`progress`、`messagesHtml`、`renderInterview`、`submitAnswer`、`complete` 及演示显式重导出 | `tests_js/modules.test.mjs` 的 participant/demo 测试覆盖页面投影、会话状态、演示接口和提交 |
| `public/js/admin/controller.mjs` | 研究人员登录、会话列表、详情、音频和 CSV 链接 | `adminLogin`、`loadAdmin`、`renderAdmin`、`showSession` | `tests_js/modules.test.mjs` 的 admin 测试验证登录、列表和详情操作相互独立；权限与文件响应由 `test_web_app_http.py` 覆盖 |
| `public/js/main.mjs` | 唯一具有启动副作用的浏览器组合根；连接各控制器并选择普通/演示入口 | `startApplication` | `test_function_inventory.py` 锁定入口；`node --check` 验证语法；HTML 入口由 `public/index.html` 的 module script 连接 |

`public/index.html` 只加载 `public/js/main.mjs`。音频 facade 通过显式导入组合 `media`、`monitor`、`semantic-cues`、`upload`、`continuous` 和 `manual`，再用 `configureAudioCallbacks` 注入跨域回调；不再依赖一个全局 `app.js` 文件。

## 训练数据与训练操作

| 模块 | 职责 | 对应测试 |
| --- | --- | --- |
| `training/qwen3_full/scripts/common.py` | 路径解析、JSONL、布尔/标签规范化、稳定散列和文件校验 | `test_training_data.py` |
| `training/qwen3_full/scripts/prepare_dataset.py` | 读取标注、检查题纲、构造目标、按参与者切分并生成摘要 | `test_training_data.py` |
| `training/qwen3_full/scripts/validate_dataset.py` | 标签、PII、诱导表达和数据集泄漏检查 | `test_training_data.py`、`test_training_operations.py` |
| `training/qwen3_full/scripts/evaluate_model.py` | 结构化输出解析及 accuracy、precision、recall、F1 汇总 | `test_training_data.py`、`test_training_operations.py`；模型推理本身使用前置条件/替身，不在 CI 下载权重 |
| `training/qwen3_full/scripts/download_model.py` | Hugging Face/ModelScope 下载编排和清单 | `test_training_operations.py` 使用替身下载器 |
| `training/qwen3_full/scripts/train_sft.py` | 配置检查、输入审计、全参数/QLoRA 训练入口和运行清单 | `test_training_operations.py` 覆盖 dry-run、配置、版本和样例数据阻断，不真正训练 |
| `training/qwen3_full/scripts/merge_adapter.py` | 合并 QLoRA 适配器并保存独立模型 | `test_training_operations.py` 使用模拟 ML 模块 |

## 脚本、语法和集成边界

- `scripts/run_tests.ps1` 先编译 Python，再运行 `tests/`，随后解析全部 `scripts/*.ps1`，最后执行 JavaScript 语法检查和 `tests_js/modules.test.mjs`。
- Windows 安装器涉及管理员权限、Winget、Docker、模型下载和 GPU 的动作只做语法检查，不在 CI 真正执行。
- 自动测试证明的是本仓库逻辑和外部服务调用约定，不证明真实麦克风、Docker、GPU、SenseVoice、CosyVoice 或 Qwen 在目标电脑上的端到端性能；正式研究前仍需真实硬件验收。
