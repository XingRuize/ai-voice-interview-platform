# Framework measurements

Scripts behind the numbers in [docs/frameworks.md](../../../docs/frameworks.md). Each one plays a recorded question from `live/cases/` into a running gateway in real time (24 kHz, 20 ms chunks, then silence like an open microphone) and prints one JSON line with `lat` = seconds from the last voiced chunk sent to the first loud audio chunk received.

| Script | Client |
|---|---|
| `direct_realtime.py` | plain WebSocket, OpenAI Realtime protocol |
| `livekit_realtime.py` | LiveKit Agents, `livekit-plugins-sophon` `RealtimeModel` |
| `pipecat_realtime.py` | Pipecat `OpenAIRealtimeLLMService` |
| `livekit_live.py` | LiveKit Agents, `sophon.LiveModel` (GPT-Live protocol, client delegation) |
| `pipecat_live.py` | Pipecat `OpenAILiveLLMService` (GPT-Live protocol) |
| `realtime_functions.py` | function call, barge-in and multi-turn checks over the Realtime protocol |
| `livekit_tools.py` | a `@function_tool` round trip through LiveKit |

```bash
pip install livekit-plugins-sophon "pipecat-ai[openai]" websockets numpy
bash run.sh 127.0.0.1:8780 3 > results.jsonl && python summarize.py results.jsonl
```
