from datetime import datetime
from typing import Optional

from pydantic import BaseModel

class EventIn(BaseModel):
    timestamp: datetime

    event_dataset: str
    event_category: str = ""
    event_action: str = ""

    event_severity: int = 0

    source_ip: Optional[str] = "0.0.0.0"
    destination_ip: Optional[str] = "0.0.0.0"

    source_port: int = 0
    destination_port: int = 0

    user_name: str = ""
    host_name: str = ""

    process_name: str = ""
    process_command_line: str = ""

    message: str = ""
    raw: str = "{}"