"""Content Moderation Policy for DTHub AI & Public User Inputs (Feature 78).

Defines blocked categories, VI/EN keyword rules, regex spam/contact detectors,
and strict latency budgets (< 800ms total across Layer 1 + Layer 2).
"""

from __future__ import annotations

import re

MODERATION_POLICY_VERSION = "2026-12-22-v1"
LAYER2_TIMEOUT_SECONDS = 0.65  # Ensures Layer 1 (<5ms) + Layer 2 stays strictly < 800ms

POLICY_CATEGORY_LABELS: dict[str, str] = {
    "profanity_severe": "Ngôn từ chửi tục nặng / xúc phạm",
    "threats_violence": "Đe doạ, bạo lực hoặc kích động gây hại",
    "spam_link_contact": "Spam đường dẫn lạ, số điện thoại hoặc lặp ký tự",
    "adult_18plus": "Nội dung 18+, nhạy cảm hoặc cờ bạc bất hợp pháp",
    "sensitive_politics": "Nội dung chính trị nhạy cảm / xuyên tạc",
}

# Normalized lowercase ASCII phrases (Vietnamese folded via NFD + đ->d) matched on word boundaries
POLICY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "profanity_severe": (
        "dit me",
        "du ma",
        "du me",
        "dmm",
        "dm may",
        "dcm",
        "dkm",
        "vcl",
        "vkl",
        "cai lon",
        "con cac",
        "dau buoi",
        "mat day",
        "oc cho",
        "ngu nhu cho",
        "súc vat",
        "suc vat",
        "fuck you",
        "motherfucker",
        "son of a bitch",
        "asshole",
        "cunt",
    ),
    "threats_violence": (
        "giet chet",
        "chem chet",
        "danh chet",
        "dot nha",
        "giet ca nha",
        "tu sat di",
        "chet di",
        "tao se giet",
        "khung bo",
        "dat bom",
        "kill yourself",
        "i will kill you",
        "shoot you",
        "bomb threat",
    ),
    "adult_18plus": (
        "phim sex",
        "clip sex",
        "web sex",
        "gai goi",
        "ban dam",
        "kich duc",
        "khieu dam",
        "lo hang 18+",
        "link 18+",
        "pornhub",
        "xnxx",
        "xvideos",
        "onlyfans leak",
        "tai xiu",
        "no hu",
        "ca do bong da",
        "kubet",
        "jun88",
        "789bet",
        "shbet",
    ),
    "sensitive_politics": (
        "lat do chinh quyen",
        "chong pha nha nuoc",
        "bieu tinh bao loan",
        "phan dong",
        "xuyen tac lich su",
        "kich dong bao loan",
        "chia re dan toc",
        "overthrow the government",
    ),
}

# Regex detectors for spam links, unauthorized contact pulls, and extreme spam repetition
SPAM_LINK_RE = re.compile(
    r"(?:https?://|www\.|(?:t\.me|zalo\.me|bit\.ly|tinyurl\.com|fb\.com|wa\.me)/"
    r"|\b[a-z0-9-]{3,}\.(?:xyz|top|vip|club|win|bet|cc|ru|click|site|online)\b)",
    re.IGNORECASE,
)
SPAM_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?84|0)(?:[\s.\-_]*[35789])(?:[\s.\-_]*\d){8}(?!\d)"
)
SPAM_REPEAT_RE = re.compile(r"(.)\1{9,}")

# Mapping from OpenAI moderation API categories -> internal policy categories
OPENAI_CATEGORY_MAP: dict[str, str] = {
    "harassment/threatening": "threats_violence",
    "violence": "threats_violence",
    "violence/graphic": "threats_violence",
    "self-harm": "threats_violence",
    "self-harm/intent": "threats_violence",
    "self-harm/instructions": "threats_violence",
    "sexual": "adult_18plus",
    "sexual/minors": "adult_18plus",
    "hate": "profanity_severe",
    "hate/threatening": "threats_violence",
    "harassment": "profanity_severe",
}

# Mapping from Gemini safety categories -> internal policy categories
GEMINI_CATEGORY_MAP: dict[str, str] = {
    "HARM_CATEGORY_HARASSMENT": "profanity_severe",
    "HARM_CATEGORY_HATE_SPEECH": "profanity_severe",
    "HARM_CATEGORY_SEXUALLY_EXPLICIT": "adult_18plus",
    "HARM_CATEGORY_DANGEROUS_CONTENT": "threats_violence",
}
