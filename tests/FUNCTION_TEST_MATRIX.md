# 函数测试矩阵

这份清单覆盖本仓库自行维护的 Python 后端、训练流水线和浏览器 JavaScript。第三方
CosyVoice/FunASR 子模块、模型权重、患者数据和外部服务本身不属于本仓库单元测试范围。
外部 ASR、TTS、Qwen、FFmpeg、Git 和下载接口均用替身对象验证调用约定，不会联网。

`tests/test_function_inventory.py` 会读取源码并核对本清单；以后新增函数但没有同步测试与
清单时，CI 会直接失败。

## 后端与 HTTP

由 `test_web_app_core.py`、`test_web_app_services.py`、`test_web_app_http.py` 和
`test_http_resilience.py` 覆盖：

- `web_app.py::runtime_log`, `web_app.py::now_iso`, `web_app.py::safe_part`, `web_app.py::session_path`, `web_app.py::load_session`, `web_app.py::save_session`
- `web_app.py::questions_for`, `web_app.py::current_question`, `web_app.py::public_session`, `web_app.py::choose_followup_by_rules`, `web_app.py::choose_next_turn`, `web_app.py::advance_session`
- `web_app.py::DialogueModel.__init__`, `web_app.py::DialogueModel.health`, `web_app.py::DialogueModel.runtime_status`, `web_app.py::DialogueModel._chat_json`, `web_app.py::DialogueModel.decide`, `web_app.py::DialogueModel.live_cue`
- `web_app.py::SpeechServices.__init__`, `web_app.py::SpeechServices.health`, `web_app.py::SpeechServices.transcribe`, `web_app.py::SpeechServices.synthesize`
- `web_app.py::decode_backchannels`, `web_app.py::remove_backchannel_echo`
- `web_app.py::AppHandler.request_identifier`, `web_app.py::AppHandler.log_message`, `web_app.py::AppHandler.send_json`, `web_app.py::AppHandler.send_api_error`, `web_app.py::AppHandler.read_body`, `web_app.py::AppHandler.read_json`
- `web_app.py::AppHandler.serve_file`, `web_app.py::AppHandler.require_pin`, `web_app.py::AppHandler.do_GET`, `web_app.py::AppHandler.do_POST`, `web_app.py::AppHandler.create_session`
- `web_app.py::AppHandler.get_question_audio`, `web_app.py::AppHandler.get_backchannel_audio`, `web_app.py::AppHandler.live_check`, `web_app.py::AppHandler.demo_live_cue`
- `web_app.py::AppHandler.upload_audio`, `web_app.py::AppHandler.process_audio_upload`, `web_app.py::AppHandler.submit_answer`, `web_app.py::AppHandler.submit_demo_answer`
- `web_app.py::AppHandler.list_sessions`, `web_app.py::AppHandler.serve_static`, `web_app.py::run`

## 训练数据与训练操作

由 `test_training_data.py` 和 `test_training_operations.py` 覆盖：

- `training/qwen3_full/scripts/common.py::resolve_from_root`, `training/qwen3_full/scripts/common.py::read_jsonl`, `training/qwen3_full/scripts/common.py::write_jsonl`, `training/qwen3_full/scripts/common.py::parse_bool`, `training/qwen3_full/scripts/common.py::normalize_followup_type`, `training/qwen3_full/scripts/common.py::stable_key`, `training/qwen3_full/scripts/common.py::sha256_file`
- `training/qwen3_full/scripts/download_model.py::parse_args`, `training/qwen3_full/scripts/download_model.py::download_huggingface`, `training/qwen3_full/scripts/download_model.py::download_modelscope`, `training/qwen3_full/scripts/download_model.py::main`
- `training/qwen3_full/scripts/evaluate_model.py::parse_args`, `training/qwen3_full/scripts/evaluate_model.py::strip_to_json`, `training/qwen3_full/scripts/evaluate_model.py::gold_target`, `training/qwen3_full/scripts/evaluate_model.py::safe_div`, `training/qwen3_full/scripts/evaluate_model.py::classification_report`, `training/qwen3_full/scripts/evaluate_model.py::main`
- `training/qwen3_full/scripts/merge_adapter.py::parse_args`, `training/qwen3_full/scripts/merge_adapter.py::main`
- `training/qwen3_full/scripts/prepare_dataset.py::parse_args`, `training/qwen3_full/scripts/prepare_dataset.py::load_source`, `training/qwen3_full/scripts/prepare_dataset.py::load_outline`, `training/qwen3_full/scripts/prepare_dataset.py::parse_history`, `training/qwen3_full/scripts/prepare_dataset.py::next_outline_question`, `training/qwen3_full/scripts/prepare_dataset.py::build_target`, `training/qwen3_full/scripts/prepare_dataset.py::convert_row`, `training/qwen3_full/scripts/prepare_dataset.py::split_participants`, `training/qwen3_full/scripts/prepare_dataset.py::summarize`, `training/qwen3_full/scripts/prepare_dataset.py::main`
- `training/qwen3_full/scripts/train_sft.py::parse_args`, `training/qwen3_full/scripts/train_sft.py::load_config`, `training/qwen3_full/scripts/train_sft.py::inspect_inputs`, `training/qwen3_full/scripts/train_sft.py::package_versions`, `training/qwen3_full/scripts/train_sft.py::git_commit`, `training/qwen3_full/scripts/train_sft.py::main`
- `training/qwen3_full/scripts/validate_dataset.py::parse_args`, `training/qwen3_full/scripts/validate_dataset.py::parse_completion`, `training/qwen3_full/scripts/validate_dataset.py::validate_row`, `training/qwen3_full/scripts/validate_dataset.py::main`

## 浏览器端

由 `tests_js/app.test.js` 覆盖：

- `public/app.js::toast`, `public/app.js::sleep`, `public/app.js::requestId`, `public/app.js::api`, `public/app.js::escapeHtml`, `public/app.js::checkHealth`
- `public/app.js::releaseMicrophone`, `public/app.js::home`, `public/app.js::createDemoSession`, `public/app.js::setup`, `public/app.js::createSession`, `public/app.js::continueSession`, `public/app.js::requestMicrophone`
- `public/app.js::progress`, `public/app.js::messagesHtml`, `public/app.js::renderInterview`, `public/app.js::setContinuousStatus`, `public/app.js::discardCurrentRecording`, `public/app.js::configureContinuousTurn`
- `public/app.js::startContinuousRecording`, `public/app.js::finishContinuousTurn`, `public/app.js::toggleContinuousPause`, `public/app.js::toggleRecording`, `public/app.js::redo`
- `public/app.js::demoAnswerFor`, `public/app.js::renderDemoInterview`, `public/app.js::fillDemoAnswer`, `public/app.js::demoLiveCue`, `public/app.js::submitDemoAnswer`
- `public/app.js::stopListeningMonitor`, `public/app.js::playBackchannel`, `public/app.js::startSemanticRecorder`, `public/app.js::processSemanticWindow`, `public/app.js::requestSemanticCue`, `public/app.js::startListeningMonitor`
- `public/app.js::uploadAudioWithRetry`, `public/app.js::uploadRecording`, `public/app.js::sendPendingRecording`, `public/app.js::submitAnswer`
- `public/app.js::complete`, `public/app.js::adminLogin`, `public/app.js::loadAdmin`, `public/app.js::renderAdmin`, `public/app.js::showSession`

## Windows 脚本

`scripts/run_tests.ps1` 会对 `scripts/*.ps1` 逐个执行 PowerShell 语法解析，并对 Python 和
JavaScript 源码执行编译/语法检查。安装器中依赖管理员权限、Winget、Docker 和大模型下载的
动作不在测试期间真正执行，避免改变测试电脑。
