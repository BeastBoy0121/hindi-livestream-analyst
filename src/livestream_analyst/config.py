from pathlib import Path

import yaml
from pydantic import BaseModel


class StreamConfig(BaseModel):
    url: str
    reresolve_seconds: int = 300
    stall_timeout_seconds: int = 15


class WhisperLiveKitConfig(BaseModel):
    host: str = "localhost"
    port: int = 8000
    language: str = "hi"
    target_language: str = "en"
    direct_english_translation: bool = False
    diarization: bool = True
    max_speakers: int = 4

    @property
    def ws_url(self) -> str:
        return f"ws://{self.host}:{self.port}/asr"


class StorageConfig(BaseModel):
    sqlite_path: str = "./data/livestream_analyst.db"


class ExportConfig(BaseModel):
    excel_path: str = "./exports/livestream_notes.xlsx"
    interval_seconds: int = 90


class WebConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8800


class SummarizationConfig(BaseModel):
    enabled: bool = False
    ollama_host: str = "http://localhost:11434"
    model: str = "qwen2.5:3b-instruct"
    interval_seconds: int = 45


class VerificationConfig(BaseModel):
    enabled: bool = False
    indictrans2_model: str = "ai4bharat/indictrans2-indic-en-dist-200M"
    divergence_agree_threshold: float = 0.75
    divergence_partial_threshold: float = 0.5


class AppConfig(BaseModel):
    stream: StreamConfig
    whisperlivekit: WhisperLiveKitConfig = WhisperLiveKitConfig()
    storage: StorageConfig = StorageConfig()
    export: ExportConfig = ExportConfig()
    web: WebConfig = WebConfig()
    summarization: SummarizationConfig = SummarizationConfig()
    verification: VerificationConfig = VerificationConfig()


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return AppConfig.model_validate(data)
