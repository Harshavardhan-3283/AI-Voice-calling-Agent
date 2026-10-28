"""Voice Agent Worker - Hello Check and Entrypoint."""

import os
import sys

from dotenv import load_dotenv

load_dotenv()


def check_environment() -> dict[str, str]:
    """Inspect environment configuration for voice worker."""
    return {
        "python_version": sys.version.split()[0],
        "stt_provider": os.getenv("STT_PROVIDER", "sarvam"),
        "llm_model": os.getenv("LLM_MODEL", "sarvam-105b"),
        "tts_voice": os.getenv("TTS_VOICE", "kavitha"),
    }


def main() -> None:
    print("[Agent Worker] Python 3.11 voice worker initialized.")
    env_info = check_environment()
    print(f"[Agent Worker] Python: {env_info['python_version']}")
    print(
        f"[Agent Worker] Configured AI Stack: STT={env_info['stt_provider']}, "
        f"LLM={env_info['llm_model']}, TTS={env_info['tts_voice']}"
    )
    print("[Agent Worker] Status: READY (Awaiting LiveKit Worker initialization in next prompt)")


if __name__ == "__main__":
    main()
