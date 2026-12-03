# Sophon-Realtime plugin for LiveKit Agents

[Sophon-Realtime](https://github.com/adventists-ai/sophon-realtime) is an open-weights, **self-hosted, full-duplex** speech-to-speech model family (Apache-2.0): it listens while it talks, decides on its own when you have finished, and answers in an expressive voice. This plugin makes it the realtime model of a LiveKit agent.

You run the model on your own GPU; nothing is sent to a third-party API.

## Install

```bash
pip install livekit-plugins-sophon
```

## Run the model (your server)

```bash
pip install "sophon-realtime[trt]" && sophon-realtime serve --port 8000      # one 80 GB GPU
git clone https://github.com/adventists-ai/sophon-realtime && cd sophon-realtime/live
BUILD=tag PORT=8000 LIVE_PORT=8780 bash start_live.sh                         # the gateway LiveKit talks to
```

Smaller GPUs: see the 4B builds in the [model list](https://github.com/adventists-ai/sophon-realtime#models).

## Use it

```python
from livekit import agents
from livekit.agents import Agent, AgentSession
from livekit.plugins import sophon


async def entrypoint(ctx: agents.JobContext):
    await ctx.connect()
    session = AgentSession(llm=sophon.RealtimeModel(base_url="http://YOUR_SERVER:8780/v1"))
    await session.start(room=ctx.room, agent=Agent(instructions="You are Nova, a friendly voice assistant. Keep replies short."))


if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
```

`base_url` can also come from `SOPHON_BASE_URL`, and the key from `SOPHON_API_KEY` (only needed if you set `SOPHON_LIVE_REALTIME_KEYS_FILE` on the gateway).

| Parameter | Default | Notes |
|---|---|---|
| `base_url` | `SOPHON_BASE_URL` | The Live gateway (`http://HOST:LIVE_PORT/v1`), not the engine port |
| `api_key` | `SOPHON_API_KEY` or any value | |
| `model` | `sophon-realtime` | |
| `voice` | `chelsie` | Or a voice you cloned on the server |

Everything else (`http_session`, `conn_options`, `max_session_duration`, tools via `@function_tool`) works as with LiveKit's OpenAI realtime plugin.

## Notes

- **Turn-taking is server-side.** Do not add a VAD or turn detector; the model hears you while it speaks, so you can interrupt it.
- **Function calling** works with the 32B builds. The 4B builds do not call tools.
- Give the agent a name and persona in `instructions`; without one the model may invent a name.
- Replies can contain sound tags such as `[laughter]` in the transcript; they are performed, not read out.

## Links

- Model and server: https://github.com/adventists-ai/sophon-realtime
- Weights: https://huggingface.co/adventists-ai
- Framework guide and measurements: https://github.com/adventists-ai/sophon-realtime/blob/main/docs/frameworks.md
