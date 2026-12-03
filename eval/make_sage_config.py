"""Build Sage's interviewer prompt (original action rules + interviewer persona + outline) and a config for GPU 7."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); PROJ = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from persona import prompt_self_tracking
DEMO = os.path.join(PROJ, "third_party", "Sage-Interaction", "demo")
base = open(os.path.join(DEMO, "sage_demo", "prompts", "frontend.txt"), encoding="utf-8").read()
extra = ("\n\nIn this session you act as a research interviewer and speak Chinese only. Never use <|delegate|>: everything you need is below.\n\n"
         + prompt_self_tracking())
os.makedirs(os.path.join(HERE, "sage"), exist_ok=True)
pf = os.path.join(HERE, "sage", "frontend_interviewer.txt"); open(pf, "w", encoding="utf-8").write(base + extra)
cfg = json.load(open(os.path.join(DEMO, "config.example.json")))
cfg.update({"checkpoint": os.path.join(PROJ, "models", "Sage-Interaction"), "frontend_prompt_file": pf,
            "backend_prompt": os.path.join(DEMO, "sage_demo", "prompts", "backend.txt"),
            "backend_base_url": "http://127.0.0.1:18900/v1", "backend_model_name": "stub", "backend_thinking": False, "prompt_wav": os.path.join(PROJ, "models", "sage_voices", "minicpm_assistant__system_ref_audio.wav"),
            "enable_scheduled_reminders": False, "max_session_seconds": 3600, "gpus": "7", "port": 18080, "worker_port": 19310})
json.dump(cfg, open(os.path.join(HERE, "sage", "config.json"), "w"), indent=1, ensure_ascii=False)
print(pf, len(base + extra), "chars")
