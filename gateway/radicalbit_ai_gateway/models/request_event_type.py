from enum import Enum


class RequestType(str, Enum):
    CHAT_COMPLETIONS = 'chat_completions'
    EMBEDDINGS = 'embeddings'
    TRANSCRIPTIONS = 'transcriptions'
    DECISION_MODEL = 'decision_model'
    MCP = 'mcp'
    A2A = 'a2a'


class RequestStatus(str, Enum):
    SUCCESS = 'success'
    HANDLED_ERROR = 'handled_error'
    UNHANDLED_ERROR = 'unhandled_error'
