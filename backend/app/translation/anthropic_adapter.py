from types import SimpleNamespace

import anthropic

ANTHROPIC_MAX_TOKENS = 4096


class AnthropicChatAdapter:
    """Wraps anthropic.Anthropic to expose the slice of the OpenAI SDK shape that
    SrtTranslator relies on: client.chat.completions.create(...).choices[0].message.content
    """

    def __init__(self, client: anthropic.Anthropic):
        self.chat = _ChatNamespace(client)


class _ChatNamespace:
    def __init__(self, client: anthropic.Anthropic):
        self.completions = _CompletionsNamespace(client)


class _CompletionsNamespace:
    def __init__(self, client: anthropic.Anthropic):
        self._client = client

    def create(self, *, model: str, messages: list[dict], response_format: dict | None = None, **_):
        system = next((m["content"] for m in messages if m["role"] == "system"), None)
        rest = [m for m in messages if m["role"] != "system"]
        response = self._client.messages.create(
            model=model, system=system, messages=rest, max_tokens=ANTHROPIC_MAX_TOKENS,
        )
        # Extended-thinking models prepend ThinkingBlock entries before the TextBlock —
        # find the actual text block instead of assuming content[0] is it.
        text_block = next(block for block in response.content if block.type == "text")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text_block.text))])
