from types import SimpleNamespace

from app.translation.anthropic_adapter import ANTHROPIC_MAX_TOKENS, AnthropicChatAdapter


class FakeAnthropicClient:
    def __init__(self, response_text: str):
        self._response_text = response_text
        self.messages = SimpleNamespace(create=self._create)
        self.last_call = None

    def _create(self, *, model, system, messages, max_tokens):
        self.last_call = {"model": model, "system": system, "messages": messages, "max_tokens": max_tokens}
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=self._response_text)])


def test_create_splits_system_message_and_passes_rest_through():
    fake_client = FakeAnthropicClient('{"translations": ["Xin chào"]}')
    adapter = AnthropicChatAdapter(fake_client)

    adapter.chat.completions.create(
        model="sonnet",
        messages=[
            {"role": "system", "content": "You are a translator."},
            {"role": "user", "content": "translate: 你好"},
        ],
        response_format={"type": "json_object"},
    )

    assert fake_client.last_call["system"] == "You are a translator."
    assert fake_client.last_call["messages"] == [{"role": "user", "content": "translate: 你好"}]
    assert fake_client.last_call["max_tokens"] == ANTHROPIC_MAX_TOKENS


def test_create_returns_openai_shaped_response():
    fake_client = FakeAnthropicClient('{"translations": ["Xin chào"]}')
    adapter = AnthropicChatAdapter(fake_client)

    response = adapter.chat.completions.create(
        model="sonnet",
        messages=[{"role": "user", "content": "translate: 你好"}],
    )

    assert response.choices[0].message.content == '{"translations": ["Xin chào"]}'


def test_create_skips_thinking_blocks_to_find_text():
    fake_client = FakeAnthropicClient('{"translations": ["Xin chào"]}')
    thinking_block = SimpleNamespace(type="thinking", thinking="reasoning about the translation")
    text_block = SimpleNamespace(type="text", text='{"translations": ["Xin chào"]}')
    fake_client.messages.create = lambda **kwargs: SimpleNamespace(content=[thinking_block, text_block])
    adapter = AnthropicChatAdapter(fake_client)

    response = adapter.chat.completions.create(
        model="claude-sonnet-4-6",
        messages=[{"role": "user", "content": "translate: 你好"}],
    )

    assert response.choices[0].message.content == '{"translations": ["Xin chào"]}'
