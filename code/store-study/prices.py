"""List prices per million tokens, checked 5 and 6 December 2026, and a per-request cost.

Each request is priced on its own. No cached input price was found for DeepSeek V4.1 Flash on
Vertex AI, so cached input is priced as ordinary input. Claude Haiku 5.5 moves to its higher band when the
prompt (cache reads included) passes 100,000 tokens.
"""

PRICES = {
    # model: (input, cached_input, output, band_threshold, band_input, band_cached, band_output)
    "claude-haiku-5-5": (0.10, 0.01, 0.50, 100_000, 0.50, 0.05, 2.50),
    "claude-fable-5-2": (8.00, 0.20, 40.00, None, None, None, None),
    "gpt-6-luna:flex": (0.05, 0.005, 0.25, 272_000, 0.10, 0.01, 0.375),
    "gpt-6-luna": (0.10, 0.01, 0.50, 272_000, 0.20, 0.02, 0.75),
    "gemini-4-neon": (3.00, 0.15, 15.00, None, None, None, None),
    "deepseek-v4.1-flash": (0.30, 0.30, 1.20, None, None, None, None),
}

PROVIDER = {
    "claude-haiku-5-5": "anthropic",
    "claude-fable-5-2": "anthropic",
    "gpt-6-luna:flex": "openai",
    "gpt-6-luna": "openai",
    "gemini-4-neon": "google",
    "deepseek-v4.1-flash": "google",
}


CACHE_WRITE_MULT = 1.25  # Anthropic and OpenAI bill cache writes at 1.25 times input


def request_cost(model: str, input_tokens: int, cached_tokens: int, output_tokens: int,
                 cache_write_tokens: int = 0) -> float:
    """Dollar cost of one request. input_tokens excludes cached and cache-write tokens."""
    p = PRICES[model]
    prompt = input_tokens + cached_tokens + cache_write_tokens
    if p[3] is not None and prompt > p[3]:
        i, c, o = p[4], p[5], p[6]
    else:
        i, c, o = p[0], p[1], p[2]
    return (input_tokens * i + cached_tokens * c + cache_write_tokens * i * CACHE_WRITE_MULT
            + output_tokens * o) / 1_000_000
