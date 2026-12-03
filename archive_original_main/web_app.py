"""Compatibility entry point for the modular interview platform.

New code should import from ``interview_platform``.  These re-exports keep the
existing launch commands and a short migration path for integrations.
"""

from interview_platform.config import (
    ADMIN_PIN,
    BASE_DIR,
    DATA_DIR,
    DEMO_QUESTIONS,
    HOST,
    LOG_DIR,
    MAX_BODY,
    PORT,
    PUBLIC_DIR,
    QUESTIONS,
    RUNTIME_LOG,
    SETTINGS,
)
from interview_platform.audio_workflow import (
    AUDIO_WORKFLOW,
    AudioWorkflow,
    FFmpegAudioConverter,
)
from interview_platform.diagnostics import LOGGER, RuntimeLogger, runtime_log
from interview_platform.dialogue import (
    AFFECT,
    COMMUNICATION,
    FOLLOWUP_TEMPLATES,
    LEADING,
    RISK,
    UNCLEAR,
    DialogueModel,
    choose_followup_by_rules,
)
from interview_platform.http_handler import AppHandler
from interview_platform.interview_flow import DIALOGUE, advance_session, choose_next_turn
from interview_platform.server import create_server, run
from interview_platform.session_service import SESSION_SERVICE, SessionService
from interview_platform.session_store import (
    current_question,
    load_session,
    now_iso,
    public_session,
    questions_for,
    safe_part,
    save_session,
    session_path,
)
from interview_platform.speech import (
    BACKCHANNELS,
    LOCK,
    SPEECH,
    UPLOAD_LOCKS,
    SpeechServices,
    decode_backchannels,
    remove_backchannel_echo,
)

__all__ = [name for name in globals() if not name.startswith("_")]


if __name__ == "__main__":
    run()
