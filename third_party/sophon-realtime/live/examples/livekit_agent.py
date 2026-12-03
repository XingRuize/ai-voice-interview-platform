"""LiveKit Agents voice agent backed by a self-hosted Sophon-Realtime model.

  pip install livekit-plugins-sophon
  # engine + gateway on YOUR_SERVER (see ../README.md):
  #   sophon-realtime serve --port 8000
  #   BUILD=tag PORT=8000 LIVE_PORT=8780 bash ../start_live.sh
  SOPHON_BASE_URL=http://YOUR_SERVER:8780/v1 python livekit_agent.py dev   # needs LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET

Live mode (GPT-Live protocol, client delegation): use sophon.LiveModel instead, see ../../docs/frameworks.md.
Tested with livekit-agents 1.9.0 and livekit-plugins-sophon 0.1.0.
"""
from livekit import agents
from livekit.agents import Agent, AgentSession, function_tool
from livekit.plugins import sophon


class Assistant(Agent):
    def __init__(self):
        # give the agent a name and a persona: without one the model may invent a name
        super().__init__(instructions="You are Nova, a friendly voice assistant. Keep replies short.")

    @function_tool
    async def get_weather(self, city: str) -> str:
        """Get the current weather for a city."""
        return f"{city}: 18 degrees, light rain"      # call your real weather API here


async def entrypoint(ctx: agents.JobContext):
    await ctx.connect()
    session = AgentSession(llm=sophon.RealtimeModel())      # base_url from SOPHON_BASE_URL
    await session.start(room=ctx.room, agent=Assistant())


if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
