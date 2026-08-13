"""Telegram message building utilities."""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class TelegramButton:
    """Telegram inline button."""

    text: str
    url: Optional[str] = None
    callback_data: Optional[str] = None


@dataclass
class TelegramMessageBuilder:
    """Builder for Telegram messages."""

    text: str
    chat_id: Optional[int] = None
    message_id: Optional[int] = None
    parse_mode: str = "HTML"
    disable_web_page_preview: bool = True
    buttons: List[List[TelegramButton]] = field(default_factory=list)

    def add_button(self, row: int, text: str, url: Optional[str] = None,
                  callback_data: Optional[str] = None) -> "TelegramMessageBuilder":
        """Add a button to message."""
        button = TelegramButton(text, url, callback_data)
        
        # Ensure row exists
        while len(self.buttons) <= row:
            self.buttons.append([])
        
        self.buttons[row].append(button)
        return self

    def add_button_row(self, buttons: List[tuple]) -> "TelegramMessageBuilder":
        """Add a row of buttons."""
        row = []
        for button_data in buttons:
            if isinstance(button_data, tuple):
                text, url, callback = button_data if len(button_data) == 3 else (button_data[0], button_data[1] if len(button_data) > 1 else None, None)
                row.append(TelegramButton(text, url, callback))
            else:
                row.append(button_data)
        self.buttons.append(row)
        return self

    def set_parse_mode(self, mode: str) -> "TelegramMessageBuilder":
        """Set message parse mode (HTML, Markdown, MarkdownV2)."""
        self.parse_mode = mode
        return self

    def escape_html(self) -> "TelegramMessageBuilder":
        """Escape HTML special characters in text."""
        replacements = {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
        }
        for old, new in replacements.items():
            self.text = self.text.replace(old, new)
        return self

    def build(self) -> Dict[str, Any]:
        """Build message dictionary."""
        message_data = {
            "text": self.text,
            "parse_mode": self.parse_mode,
            "disable_web_page_preview": self.disable_web_page_preview,
        }
        
        if self.chat_id is not None:
            message_data["chat_id"] = self.chat_id
        
        if self.message_id is not None:
            message_data["message_id"] = self.message_id
        
        if self.buttons:
            reply_markup = {"inline_keyboard": []}
            for button_row in self.buttons:
                row_data = []
                for button in button_row:
                    button_dict = {"text": button.text}
                    if button.url:
                        button_dict["url"] = button.url
                    if button.callback_data:
                        button_dict["callback_data"] = button.callback_data
                    row_data.append(button_dict)
                reply_markup["inline_keyboard"].append(row_data)
            message_data["reply_markup"] = reply_markup
        
        return message_data
