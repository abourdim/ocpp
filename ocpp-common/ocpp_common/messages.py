"""OCPP 1.6J message framing — Call, CallResult, CallError."""
import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional
from .enums import MessageType, OCPPError


@dataclass
class OCPPMessage:
    """Base OCPP message."""
    message_type: MessageType = MessageType.CALL
    message_id: str = ""
    raw: str = ""

    @staticmethod
    def parse(raw: str) -> 'OCPPMessage':
        """Parse a raw JSON OCPP message string."""
        data = json.loads(raw)
        if not isinstance(data, list) or len(data) < 3:
            raise ValueError(f"Invalid OCPP message format: {raw[:100]}")
        msg_type = data[0]
        if msg_type == MessageType.CALL:
            return Call(message_id=data[1], action=data[2], payload=data[3] if len(data) > 3 else {}, raw=raw)
        elif msg_type == MessageType.CALL_RESULT:
            return CallResult(message_id=data[1], payload=data[2] if len(data) > 2 else {}, raw=raw)
        elif msg_type == MessageType.CALL_ERROR:
            return CallError(
                message_id=data[1],
                error_code=data[2] if len(data) > 2 else "GenericError",
                error_description=data[3] if len(data) > 3 else "",
                error_details=data[4] if len(data) > 4 else {},
                raw=raw
            )
        else:
            raise ValueError(f"Unknown message type: {msg_type}")


@dataclass
class Call(OCPPMessage):
    """OCPP Call [2] — request message."""
    action: str = ""
    payload: dict = field(default_factory=dict)

    def __post_init__(self):
        self.message_type = MessageType.CALL
        if not self.message_id:
            self.message_id = str(uuid.uuid4())[:8]

    def to_json(self) -> str:
        return json.dumps([MessageType.CALL, self.message_id, self.action, self.payload])

    def create_result(self, payload: dict = None) -> 'CallResult':
        return CallResult(message_id=self.message_id, payload=payload or {})

    def create_error(self, code: str = "InternalError", desc: str = "", details: dict = None) -> 'CallError':
        return CallError(message_id=self.message_id, error_code=code, error_description=desc, error_details=details or {})


@dataclass
class CallResult(OCPPMessage):
    """OCPP CallResult [3] — success response."""
    payload: dict = field(default_factory=dict)

    def __post_init__(self):
        self.message_type = MessageType.CALL_RESULT

    def to_json(self) -> str:
        return json.dumps([MessageType.CALL_RESULT, self.message_id, self.payload])


@dataclass
class CallError(OCPPMessage):
    """OCPP CallError [4] — error response."""
    error_code: str = "GenericError"
    error_description: str = ""
    error_details: dict = field(default_factory=dict)

    def __post_init__(self):
        self.message_type = MessageType.CALL_ERROR

    def to_json(self) -> str:
        return json.dumps([MessageType.CALL_ERROR, self.message_id, self.error_code, self.error_description, self.error_details])
