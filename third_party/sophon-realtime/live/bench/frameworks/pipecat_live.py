import asyncio, json, sys, time, numpy as np
from loguru import logger; logger.remove()
from pipecat.frames.frames import LLMContextFrame, InputAudioRawFrame, TTSAudioRawFrame, LLMTextFrame, EndFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask, PipelineParams
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.services.openai.live.llm import OpenAILiveLLMService
from pipecat.processors.aggregators.llm_context import LLMContext
from common import *
URL, WAV = sys.argv[1], sys.argv[2]
R = {"client": "pipecat-live", "wav": WAV.split("/")[-1], "lat": None, "text": ""}; T_END = [None]
class Sink(FrameProcessor):
    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if hasattr(frame, "audio") and not isinstance(frame, InputAudioRawFrame):
            if R["lat"] is None and T_END[0] and loud(frame.audio): R["lat"] = time.monotonic() - T_END[0]
        elif isinstance(frame, LLMTextFrame): R["text"] += frame.text
        await self.push_frame(frame, direction)
async def main():
    llm = OpenAILiveLLMService(api_key="any", base_url=URL)
    task = PipelineTask(Pipeline([llm, Sink()]), params=PipelineParams(audio_in_sample_rate=SR, audio_out_sample_rate=SR))
    async def feed():
        await task.queue_frame(LLMContextFrame(LLMContext(messages=[{"role": "system", "content": "You are Nova, a friendly voice assistant. Keep replies short."}])))
        await asyncio.sleep(3)
        a, last = load(WAV); t0 = time.monotonic(); sil = np.zeros(STEP, np.int16).tobytes()
        for k, i in enumerate(range(0, len(a), STEP)):
            await task.queue_frame(InputAudioRawFrame(a[i:i + STEP].tobytes(), SR, 1))
            if k == last: T_END[0] = time.monotonic()
            await asyncio.sleep(max(0, t0 + (k + 1) * 0.02 - time.monotonic()))
        k0 = k
        while R["lat"] is None and time.monotonic() - T_END[0] < 15:
            k0 += 1; await task.queue_frame(InputAudioRawFrame(sil, SR, 1))
            await asyncio.sleep(max(0, t0 + (k0 + 1) * 0.02 - time.monotonic()))
        await asyncio.sleep(3); await task.queue_frame(EndFrame())
    await asyncio.gather(PipelineRunner(handle_sigint=False).run(task), feed())
    print(json.dumps(R, ensure_ascii=False))
asyncio.run(main())
