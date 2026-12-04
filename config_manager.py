import os
import json
import base64
import hmac
import time
import re
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
if os.environ.get("VERCEL") == "1":
    TMP_CONFIG = "/tmp/config.json"
    if not os.path.exists(TMP_CONFIG) and os.path.exists(CONFIG_FILE):
        try:
            import shutil
            shutil.copyfile(CONFIG_FILE, TMP_CONFIG)
        except Exception:
            pass
    if os.path.exists(TMP_CONFIG):
        CONFIG_FILE = TMP_CONFIG

DEFAULT_TOKEN_SET = {
    "id": "token_default",
    "name": "Token mặc định (iOS StoreKit 2)",
    "fetch_token": "",
    "app_transaction": ""
}
DEFAULT_CONFIG = {
    "payment": {
        "bank_id": "970454",
        "bank_name": "Ngân Hàng Bản Việt (BVBank - ZaloPay)",
        "account_number": "99ZP24261M43061759",
        "account_name": "ZALOPAY_DINH TUAN HUNG",
        "packages": {
            "no_dns": {
                "id": "no_dns",
                "name": "Không Giữ Gold (1 Lần)",
                "price": 10000,
                "price_formatted": "10.000đ",
                "badge": "Không Bảo Hành ⚠️",
                "desc": "Chỉ cài 1 lần duy nhất, không bảo hành, không kèm VPN/DNS, có thể mất Gold bất cứ lúc nào khi Locket quét.",
                "warning": "Không bảo hành • Không kèm VPN/DNS • Có thể mất bất kì lúc nào",
                "has_dns": False
            },
            "with_dns": {
                "id": "with_dns",
                "name": "Giữ Gold (Vĩnh Viễn)",
                "price": 30000,
                "price_formatted": "30.000đ",
                "badge": "Khuyên Dùng ⭐",
                "desc": "Kèm cấu hình DNS bảo vệ, bảo hành trọn đời, chuyển 1 lần dùng liên tục vĩnh viễn.",
                "warning": "Mở tải DNS để giữ Gold vĩnh viễn trên iOS",
                "has_dns": True
            }
        },
        "thueapibank": {
            "enabled": True,
            "token": os.getenv("THUEAPIBANK_TOKEN", ""),
            "signature": os.getenv("THUEAPIBANK_SIGNATURE", ""),
            "phone": os.getenv("ZALOPAY_PHONE", "")
        }
    },
    "api_tokens": {
        "revenuecat_bearer": "",
        "firebase_appcheck": "",
        "token_sets": [DEFAULT_TOKEN_SET]
    },
    "telegram": {
        "bot_token": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "chat_id": os.getenv("TELEGRAM_CHAT_ID", "")
    },
    "hotlike_services": {
        "fire": {
            "enabled": True,
            "min_quantity": 2000,
            "price_tiers": [
                {"quantity": 1000, "provider_cost": 1000},
                {"quantity": 2000, "provider_cost": 2000},
                {"quantity": 5000, "provider_cost": 5000},
                {"quantity": 10000, "provider_cost": 9000},
                {"quantity": 20000, "provider_cost": 16000},
                {"quantity": 40000, "provider_cost": 30000},
                {"quantity": 50000, "provider_cost": 39000},
                {"quantity": 100000, "provider_cost": 69000}
            ],
            "markup_percent": 200,
            "provider_service_id": ""
        },
        "moment": {
            "enabled": True,
            "min_quantity": 2000,
            "price_tiers": [
                {"quantity": 1000, "provider_cost": 800},
                {"quantity": 10000, "provider_cost": 8000},
                {"quantity": 20000, "provider_cost": 15000},
                {"quantity": 50000, "provider_cost": 38000},
                {"quantity": 100000, "provider_cost": 75000},
                {"quantity": 200000, "provider_cost": 140000},
                {"quantity": 400000, "provider_cost": 220000},
                {"quantity": 500000, "provider_cost": 250000},
                {"quantity": 1000000, "provider_cost": 350000}
            ],
            "markup_percent": 200,
            "provider_service_id": ""
        },
        "balance_alert_threshold": 2000
    },
    "margin_guard": {
        "enabled": True,
        "min_margin_pct": 20,
        "action_mode": "auto_raise",
        "round_step": 500
    },
    "partner_topup": {
        "autonhanh": {
            "bank_bin": "",
            "account_no": "",
            "account_name": "",
            "transfer_memo": "",
            "topup_amount_vnd": 100000,
            "qr_image_url": ""
        },
        "tangtim": {
            "bank_bin": "",
            "account_no": "",
            "account_name": "",
            "transfer_memo": "",
            "topup_amount_vnd": 100000,
            "qr_image_url": ""
        }
    },
    "vip_enabled": True,
    "vip_tiers": [
        {"name": "VIP Bạc", "min_spent": 100000, "discount_pct": 5, "tier": "SILVER", "badge_color": "#94a3b8"},
        {"name": "VIP Vàng", "min_spent": 300000, "discount_pct": 10, "tier": "GOLD", "badge_color": "#f59e0b"}
    ],
    "shop_info": {
        "support_zalo": "https://zalo.me/0899195660",
        "support_phone": "0899195660",
        "support_telegram": "https://t.me/dth260106",
        "processing_time": "1 - 3 Phút",
        "announcement": "🔥 Hệ thống nạp tự động 24/7!",
        "guarantee_policy": "Cam kết uy tín 100%, hỗ trợ tận tâm 24/7."
    },
    "mobileconfig": "LocketGold.mobileconfig",
    "popup_announcement": {
        "enabled": True,
        "title": "🎉 THÔNG BÁO TỪ HỆ THỐNG",
        "content": "Chào mừng bạn đến với DTH Services! Chúc bạn một ngày tốt lành.",
        "updated_at": 1730718000
    }
}


def format_currency_vnd(amount):
    """Format integer/float amount to VND display string (e.g. 10000 -> 10.000đ)."""
    try:
        val = int(amount)
        return f"{val:,}".replace(",", ".") + "đ"
    except Exception:
        return f"{amount}đ"


def decode_jwt_payload(token_str):
    """Decode JWT payload (part 2) without verifying signature to inspect expiration and details."""
    if not token_str or not isinstance(token_str, str):
        return None
    parts = token_str.strip().split(".")
    if len(parts) < 2:
        return None
    try:
        # Base64url decode payload
        payload_b64 = parts[1]
        # Pad payload to multiple of 4
        remainder = len(payload_b64) % 4
        if remainder > 0:
            payload_b64 += "=" * (4 - remainder)
        decoded_bytes = base64.urlsafe_b64decode(payload_b64)
        return json.loads(decoded_bytes.decode("utf-8", errors="replace"))
    except Exception:
        return None


def get_token_summary(token_set):
    """Analyze token_set and extract expiration, product_id, validity status."""
    info = {
        "id": token_set.get("id"),
        "name": token_set.get("name", "Unnamed Token"),
        "active": token_set.get("active", True),
        "is_sandbox": token_set.get("is_sandbox", False),
        "product_id": token_set.get("product_id", "locket_199_1m"),
        "subscription_period": "Gói 1 Tháng",
        "transaction_id": token_set.get("transaction_id", ""),
        "created_at": token_set.get("created_at", ""),
        "purchase_date": None,
        "original_purchase_date": None,
        "signed_date": None,
        "expires_at": None,
        "is_expired": False,
        "days_diff": 0,
        "days_text": "",
        "status_text": "Hoạt động",
        "compatibility": "Dùng vĩnh viễn với gói Giữ Gold (DNS)",
        "expiry_note": "",
        "environment": "Production",
        "has_fetch_token": bool(token_set.get("fetch_token")),
        "has_app_transaction": bool(token_set.get("app_transaction")),
        "has_hashes": bool(token_set.get("hash_params") and token_set.get("hash_headers")),
        "last_tested": token_set.get("last_tested", None),
        "test_status": token_set.get("test_status", None),
    }

    # Inspect both tokens (fetch_token and app_transaction) to find StoreKit 2 transaction info
    candidates = [
        decode_jwt_payload(token_set.get("fetch_token", "")),
        decode_jwt_payload(token_set.get("app_transaction", ""))
    ]

    for data in candidates:
        if not data or not isinstance(data, dict):
            continue
        if "productId" in data and not info.get("product_id"):
            info["product_id"] = data["productId"]
        if "environment" in data and not info.get("environment"):
            info["environment"] = data["environment"]
        if "transactionId" in data and not info.get("transaction_id"):
            info["transaction_id"] = str(data["transactionId"])
        if "originalPurchaseDate" in data and not info.get("original_purchase_date"):
            try:
                opts = int(data["originalPurchaseDate"]) / 1000
                info["original_purchase_date"] = datetime.fromtimestamp(opts).strftime("%d/%m/%Y %H:%M:%S")
            except Exception:
                pass
        if "purchaseDate" in data and not info.get("purchase_date"):
            try:
                pts = int(data["purchaseDate"]) / 1000
                info["purchase_date"] = datetime.fromtimestamp(pts).strftime("%d/%m/%Y %H:%M:%S")
            except Exception:
                pass
        if "signedDate" in data and not info.get("signed_date"):
            try:
                sts = int(data["signedDate"]) / 1000
                info["signed_date"] = datetime.fromtimestamp(sts).strftime("%d/%m/%Y %H:%M:%S")
            except Exception:
                pass
        if "expiresDate" in data and not info.get("expires_at"):
            try:
                exp_ts = int(data["expiresDate"]) / 1000
                exp_dt = datetime.fromtimestamp(exp_ts)
                now_ts = datetime.now().timestamp()
                info["expires_at"] = exp_dt.strftime("%d/%m/%Y %H:%M:%S")
                diff = int((exp_ts - now_ts) / 86400)
                info["days_diff"] = diff
                if diff >= 0:
                    info["is_expired"] = False
                    info["days_text"] = f"Còn {diff} ngày"
                    info["status_text"] = f"Còn hạn ({diff} ngày)"
                    info["compatibility"] = "Dùng tốt cho tất cả các gói"
                    info["expiry_note"] = f"Còn {diff} ngày chu kỳ thanh toán Apple. Hoạt động hoàn hảo cho mọi gói bán."
                else:
                    info["is_expired"] = True
                    abs_days = abs(diff)
                    info["days_text"] = f"Quá hạn {abs_days} ngày"
                    info["status_text"] = f"Hết hạn chu kỳ ({abs_days} ngày trước)"
                    info["compatibility"] = "Cần thay Token còn hạn"
                    info["expiry_note"] = f"Chu kỳ Apple gốc kết thúc vào {info['expires_at']} ({abs_days} ngày trước). Khi khôi phục sẽ bị lỗi SERVER_ACCEPTED_BUT_NO_GOLD (không kích hoạt được Gold). Vui lòng cập nhật Token mới còn hạn!"
            except Exception:
                pass
        elif "exp" in data and not info.get("expires_at"):
            try:
                exp_ts = int(data["exp"])
                exp_dt = datetime.fromtimestamp(exp_ts)
                now_ts = datetime.now().timestamp()
                info["expires_at"] = exp_dt.strftime("%d/%m/%Y %H:%M:%S")
                diff = int((exp_ts - now_ts) / 86400)
                info["days_diff"] = diff
                if diff >= 0:
                    info["is_expired"] = False
                    info["days_text"] = f"Còn {diff} ngày"
                    info["status_text"] = f"Còn hạn ({diff} ngày)"
                    info["compatibility"] = "Dùng tốt cho tất cả các gói"
                    info["expiry_note"] = f"Còn {diff} ngày chu kỳ thanh toán Apple."
                else:
                    info["is_expired"] = True
                    abs_days = abs(diff)
                    info["days_text"] = f"Quá hạn {abs_days} ngày"
                    info["status_text"] = f"Hết hạn chu kỳ ({abs_days} ngày trước)"
                    info["compatibility"] = "Cần thay Token còn hạn"
                    info["expiry_note"] = f"Chu kỳ Apple gốc kết thúc vào {info['expires_at']} ({abs_days} ngày trước). Token hết hạn sẽ không cấp được Gold active!"
            except Exception:
                pass

    pid = (info.get("product_id") or "").lower()
    if "1m" in pid or "month" in pid:
        info["subscription_period"] = "Gói 1 Tháng"
    elif "1y" in pid or "year" in pid:
        info["subscription_period"] = "Gói 1 Năm"
    elif "life" in pid:
        info["subscription_period"] = "Gói Vĩnh Viễn"
    else:
        info["subscription_period"] = "Gói Thuê Bao"

    return info


def parse_raw_token_request(raw_text):
    """
    Parse raw HTTP request, Proxyman, Charles, cURL, or JSON payload to extract:
    - fetch_token
    - app_transaction
    - transaction_id
    - product_id
    - hash_params (X-Post-Params-Hash)
    - hash_headers (X-Headers-Hash)
    - is_sandbox (X-Is-Sandbox)
    - revenuecat_bearer (Authorization: Bearer appl_...)
    """
    if not raw_text or not isinstance(raw_text, str):
        return None, "Nội dung đầu vào trống."

    text = raw_text.strip()
    extracted = {
        "name": f"Imported {datetime.now().strftime('%d/%m %H:%M:%S')}",
        "is_sandbox": False,
        "active": True,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    # 1. Try JSON directly or search for embedded JSON object in text
    try:
        json_obj = None
        if text.startswith("{") and text.endswith("}"):
            json_obj = json.loads(text)
        else:
            json_match = re.search(r"(\{[\s\S]*\})", text)
            if json_match:
                try:
                    json_obj = json.loads(json_match.group(1))
                except Exception:
                    pass

        if isinstance(json_obj, dict):
            if "fetch_token" in json_obj:
                extracted["fetch_token"] = json_obj["fetch_token"]
            if "app_transaction" in json_obj:
                extracted["app_transaction"] = json_obj["app_transaction"]
            if "transaction_id" in json_obj:
                extracted["transaction_id"] = str(json_obj["transaction_id"])
            if "product_id" in json_obj:
                extracted["product_id"] = json_obj["product_id"]
            if "price" in json_obj:
                extracted["price"] = str(json_obj["price"])
            if "currency" in json_obj:
                extracted["currency"] = str(json_obj["currency"])
            if "store_country" in json_obj:
                extracted["store_country"] = str(json_obj["store_country"])
            if "subscription_group_id" in json_obj:
                extracted["subscription_group_id"] = str(json_obj["subscription_group_id"])
    except Exception:
        pass

    # 2. Regex extractors for headers and JSON fields inside raw text
    patterns = {
        "hash_params": [
            r"x-post-params-hash:\s*([a-zA-Z0-9_,:\-]+)",
            r'["\']x-post-params-hash["\']\s*:\s*["\']([^"\']+)["\']',
            r"-H\s+['\"]x-post-params-hash:\s*([^'\"]+)['\"]"
        ],
        "hash_headers": [
            r"x-headers-hash:\s*([a-zA-Z0-9_,:\-]+)",
            r'["\']x-headers-hash["\']\s*:\s*["\']([^"\']+)["\']',
            r"-H\s+['\"]x-headers-hash:\s*([^'\"]+)['\"]"
        ],
        "is_sandbox": [
            r"x-is-sandbox:\s*(true|false)",
            r'["\']x-is-sandbox["\']\s*:\s*["\']?(true|false)["\']?',
            r"-H\s+['\"]x-is-sandbox:\s*(true|false)['\"]"
        ],
        "fetch_token": [
            r'["\']fetch_token["\']\s*:\s*["\']([^"\']+)["\']',
            r"fetch_token=([A-Za-z0-9_\-\.\s]+)"
        ],
        "app_transaction": [
            r'["\']app_transaction["\']\s*:\s*["\']([^"\']+)["\']',
            r"app_transaction=([A-Za-z0-9_\-\.\s]+)"
        ],
        "transaction_id": [
            r'["\']transaction_id["\']\s*:\s*["\']?([0-9]+)["\']?',
            r"transaction_id=([0-9]+)"
        ],
        "product_id": [
            r'["\']product_id["\']\s*:\s*["\']([^"\']+)["\']',
            r"product_id=([A-Za-z0-9_\-\.]+)"
        ],
        "bearer_token": [
            r"[Aa]uthorization:\s*(Bearer\s+appl_[A-Za-z0-9_]+)",
            r"-H\s+['\"][Aa]uthorization:\s*(Bearer\s+appl_[A-Za-z0-9_]+)['\"]"
        ]
    }

    for key, regex_list in patterns.items():
        if key in extracted and extracted[key]:
            continue
        for p in regex_list:
            m = re.search(p, text, re.IGNORECASE)
            if m:
                val = m.group(1).strip()
                if key == "is_sandbox":
                    extracted["is_sandbox"] = (val.lower() == "true")
                elif key == "bearer_token":
                    extracted["revenuecat_bearer"] = val
                else:
                    extracted[key] = val
                break

    # Clean any whitespace or newlines inside tokens
    if extracted.get("fetch_token"):
        extracted["fetch_token"] = re.sub(r"[\s\r\n]+", "", str(extracted["fetch_token"]))
    if extracted.get("app_transaction"):
        extracted["app_transaction"] = re.sub(r"[\s\r\n]+", "", str(extracted["app_transaction"]))

    # Check minimum required tokens or search whole text without linebreaks
    if not extracted.get("fetch_token") or not extracted.get("app_transaction"):
        clean_oneline_text = re.sub(r"[\s\r\n]+", "", text)
        jwt_matches = re.findall(r"(eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)", clean_oneline_text)
        if len(jwt_matches) >= 2:
            if not extracted.get("fetch_token"):
                extracted["fetch_token"] = jwt_matches[0]
            if not extracted.get("app_transaction"):
                extracted["app_transaction"] = jwt_matches[1]

    if not extracted.get("fetch_token") or not extracted.get("app_transaction"):
        return None, "Không tìm thấy 'fetch_token' hoặc 'app_transaction' trong nội dung bạn dán."

    # Auto-detect if fetch_token and app_transaction were inverted (StoreKit 2 JWS format)
    ft_payload = decode_jwt_payload(extracted["fetch_token"]) or {}
    at_payload = decode_jwt_payload(extracted["app_transaction"]) or {}
    if "receiptType" in ft_payload and "transactionId" in at_payload:
        # Swap them back to correct fields
        extracted["fetch_token"], extracted["app_transaction"] = extracted["app_transaction"], extracted["fetch_token"]
        ft_payload, at_payload = at_payload, ft_payload

    # Default fallback values
    if not extracted.get("transaction_id"):
        extracted["transaction_id"] = str(ft_payload.get("transactionId") or "570002518164026")
    if not extracted.get("product_id"):
        extracted["product_id"] = str(ft_payload.get("productId") or "locket_199_1m")
    if "hash_params" not in extracted:
        extracted["hash_params"] = ""
    else:
        extracted["hash_params"] = extracted["hash_params"].strip()
    if "hash_headers" not in extracted:
        extracted["hash_headers"] = ""
    else:
        extracted["hash_headers"] = extracted["hash_headers"].strip()

    # Generate a readable name using the token info
    token_info = get_token_summary(extracted)
    exp_suffix = f" (Hạn: {token_info['expires_at'].split(' ')[0]})" if token_info.get("expires_at") else ""
    extracted["name"] = f"Token iOS {datetime.now().strftime('%d/%m %H:%M')}{exp_suffix}"
    extracted["id"] = f"token_{int(time.time())}"

    return extracted, None


class ConfigManager:
    def __init__(self, config_path=CONFIG_FILE):
        self.config_path = config_path
        self._last_github_pull_time = 0
        self._data = None
        self.load()

    def fetch_config_from_github(self):
        """Fetches the latest config.json directly from GitHub repository contents API."""
        try:
            import urllib.request
            gh = self.get_data().get("github", {})
            repo = gh.get("repo") or "dth20006/gop3web"
            pat = gh.get("token") or os.environ.get("GITHUB_TOKEN", "")
            url = f"https://api.github.com/repos/{repo}/contents/config.json"
            headers = {
                "Authorization": f"Bearer {pat}",
                "User-Agent": "LocketConfig-Sync",
                "Accept": "application/vnd.github.v3+json"
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw = base64.b64decode(data.get("content", "")).decode("utf-8")
                loaded = json.loads(raw)
                if isinstance(loaded, dict) and "api_tokens" in loaded:
                    return loaded
        except Exception:
            pass
        return None

    def load(self, force=False):
        """Load configuration from config.json or initialize with defaults with RAM cache."""
        now = time.time()
        mtime = 0
        if os.path.exists(self.config_path):
            try:
                mtime = os.path.getmtime(self.config_path)
            except Exception:
                pass

        # In-memory RAM cache hit: avoid repeated disk reads and JSON parsing on every serverless invocation
        if not force and self._data is not None:
            last_load = getattr(self, "_last_load_time", 0)
            last_mtime = getattr(self, "_last_disk_mtime", 0)
            if (now - last_load) < 5.0 and (mtime == last_mtime or mtime == 0):
                return self._data

        disk_loaded = None
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    disk_loaded = json.load(f)
            except Exception as e:
                print(f"Warning: Failed to load {self.config_path}: {e}")

        # Only pull from GitHub when explicitly enabled in config (disabled by default; PostgreSQL is primary)
        gh_loaded = None
        gh_cfg = (disk_loaded or {}).get("github", {}) if isinstance(disk_loaded, dict) else {}
        if gh_cfg.get("sync_enabled") is True and ((now - getattr(self, "_last_github_pull_time", 0)) > 60 or not disk_loaded):
            gh_loaded = self.fetch_config_from_github()
            if gh_loaded:
                self._last_github_pull_time = now

        # Ensure all keys from DEFAULT_CONFIG are present
        merged = json.loads(json.dumps(DEFAULT_CONFIG))
        if disk_loaded and isinstance(disk_loaded, dict):
            self._deep_update(merged, disk_loaded)
        if gh_loaded and isinstance(gh_loaded, dict):
            self._deep_update(merged, gh_loaded)
            if os.environ.get("VERCEL") == "1":
                try:
                    with open(self.config_path, "w", encoding="utf-8") as f:
                        json.dump(merged, f, indent=2, ensure_ascii=False)
                except Exception:
                    pass

        if not isinstance(merged.get("margin_guard"), dict):
            merged["margin_guard"] = json.loads(json.dumps(DEFAULT_CONFIG["margin_guard"]))
        else:
            for mk, mv in DEFAULT_CONFIG["margin_guard"].items():
                merged["margin_guard"].setdefault(mk, mv)

        self._data = merged
        self._last_load_time = now
        self._last_disk_mtime = mtime
        return self._data

    def _deep_update(self, base, update):
        for k, v in update.items():
            if k == "token_sets" and isinstance(v, list):
                if not v and base.get("token_sets"):
                    continue
                base[k] = v
            elif isinstance(v, dict) and k in base and isinstance(base[k], dict):
                self._deep_update(base[k], v)
            else:
                base[k] = v

    def sync_github_now(self):
        try:
            if not self._data or not isinstance(self._data, dict):
                return False, "Dữ liệu trống"
            import urllib.request
            gh = self.get_data().get("github", {})
            repo = gh.get("repo") or "dth20006/gop3web"
            pat = gh.get("token") or os.environ.get("GITHUB_TOKEN", "")
            url = f"https://api.github.com/repos/{repo}/contents/config.json"
            headers = {
                "Authorization": f"Bearer {pat}",
                "User-Agent": "LocketConfig-Sync",
                "Accept": "application/vnd.github.v3+json",
                "Content-Type": "application/json"
            }
            sha = None
            try:
                req_get = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req_get, timeout=5) as r_get:
                    meta = json.loads(r_get.read().decode("utf-8"))
                    sha = meta.get("sha")
            except Exception:
                pass

            content_bytes = json.dumps(self._data, indent=2, ensure_ascii=False).encode("utf-8")
            b64 = base64.b64encode(content_bytes).decode("ascii")
            body = {
                "message": "sync config.json [skip ci]",
                "content": b64
            }
            if sha:
                body["sha"] = sha
            req_put = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="PUT")
            with urllib.request.urlopen(req_put, timeout=7) as r_put:
                return True, "OK"
        except Exception as e:
            return False, str(e)

    def _sync_github_async(self):
        def _task():
            self.sync_github_now()
        import threading
        threading.Thread(target=_task, daemon=True).start()

    def save(self, sync_github=False):
        """Persist current configuration to config.json."""
        self._last_load_time = time.time()
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
            try:
                self._last_disk_mtime = os.path.getmtime(self.config_path)
            except Exception:
                pass
            if sync_github and self.get_data().get("github", {}).get("sync_enabled") is True:
                self._sync_github_async()
            return True
        except Exception as e:
            if os.environ.get("VERCEL") == "1" and self.config_path != "/tmp/config.json":
                try:
                    self.config_path = "/tmp/config.json"
                    with open(self.config_path, "w", encoding="utf-8") as f:
                        json.dump(self._data, f, indent=2, ensure_ascii=False)
                    try:
                        self._last_disk_mtime = os.path.getmtime(self.config_path)
                    except Exception:
                        pass
                    if sync_github and self.get_data().get("github", {}).get("sync_enabled") is True:
                        self._sync_github_async()
                    return True
                except Exception as inner_e:
                    print(f"Error saving to /tmp/config.json: {inner_e}")
            print(f"Error saving {self.config_path}: {e}")
            return False

    def get_data(self):
        now = time.time()
        if self._data is None:
            self.load()
        elif self._data.get("github", {}).get("sync_enabled") is True and (now - getattr(self, "_last_github_pull_time", 0)) > 60:
            self.load(force=True)
        return self._data

    # Admin Password
    def verify_password(self, password):
        configured_password = os.environ.get("ADMIN_PASSWORD") or self.get_data().get("admin_password")
        return bool(configured_password) and hmac.compare_digest(
            str(password).encode("utf-8"),
            str(configured_password).encode("utf-8")
        )

    def set_admin_password(self, new_password):
        if not new_password or not str(new_password).strip():
            return False, "Mật khẩu không được để trống."
        self.get_data()["admin_password"] = str(new_password).strip()
        self.save()
        return True, "Cập nhật mật khẩu thành công."

    # Payment & Packages
    def get_payment_config(self):
        data = self.get_data().get("payment", {})
        # Ensure price_formatted are up to date
        for pkg_id, pkg in data.get("packages", {}).items():
            if "price" in pkg:
                pkg["price_formatted"] = format_currency_vnd(pkg["price"])
        return data

    def update_package_price(self, package_id, price, name=None, badge=None, desc=None, warning=None):
        payment = self.get_data().setdefault("payment", {})
        packages = payment.setdefault("packages", {})
        if package_id not in packages:
            return False, f"Gói '{package_id}' không tồn tại."

        pkg = packages[package_id]
        try:
            num_price = int(price)
            if num_price < 0:
                return False, "Giá tiền không được nhỏ hơn 0."
            pkg["price"] = num_price
            pkg["price_formatted"] = format_currency_vnd(num_price)
        except (ValueError, TypeError):
            return False, "Giá tiền phải là số hợp lệ."

        if name:
            pkg["name"] = str(name).strip()
        if badge:
            pkg["badge"] = str(badge).strip()
        if desc:
            pkg["desc"] = str(desc).strip()
        if warning is not None:
            pkg["warning"] = str(warning).strip()

        self.save()
        return True, "Cập nhật giá gói thành công."

    def update_bank_info(self, bank_id, bank_name, account_number, account_name):
        payment = self.get_data().setdefault("payment", {})
        payment["bank_id"] = str(bank_id).strip().upper()
        payment["bank_name"] = str(bank_name).strip()
        payment["account_number"] = str(account_number).strip().replace(" ", "")
        payment["account_name"] = str(account_name).strip().upper()
        self.save()
        return True, "Cập nhật thông tin ngân hàng thành công."

    # API Tokens
    def get_api_tokens(self):
        return self.get_data().get("api_tokens", {})

    def get_token_sets(self):
        return self.get_api_tokens().get("token_sets", [])

    def get_token_sets_summaries(self):
        sets = self.get_token_sets()
        return [get_token_summary(t) for t in sets]

    def get_active_token_sets(self):
        sets = self.get_token_sets()
        active = [t for t in sets if t.get("active", True)]
        target_list = active if active else sets

        def sort_priority(t):
            st = t.get("test_status")
            summ = get_token_summary(t)
            is_exp = summ.get("is_expired", False)
            if st == "200_OK":
                return 0 if not is_exp else 1
            elif not st:
                return 2
            else:
                return 3

        return sorted(target_list, key=sort_priority)

    def add_token_set(self, token_data):
        """Add a new token set to the top of token_sets."""
        if not token_data.get("fetch_token") or not token_data.get("app_transaction"):
            return False, "fetch_token và app_transaction là bắt buộc."

        # Sanitize whitespace / line breaks
        token_data["fetch_token"] = re.sub(r"[\s\r\n]+", "", str(token_data["fetch_token"]))
        token_data["app_transaction"] = re.sub(r"[\s\r\n]+", "", str(token_data["app_transaction"]))

        # Auto-detect inverted tokens
        ft_p = decode_jwt_payload(token_data["fetch_token"]) or {}
        at_p = decode_jwt_payload(token_data["app_transaction"]) or {}
        if "receiptType" in ft_p and "transactionId" in at_p:
            token_data["fetch_token"], token_data["app_transaction"] = token_data["app_transaction"], token_data["fetch_token"]

        if not token_data.get("id"):
            token_data["id"] = f"token_{int(time.time())}"
        if not token_data.get("name"):
            token_data["name"] = f"Token {datetime.now().strftime('%d/%m %H:%M')}"
        if "active" not in token_data:
            token_data["active"] = True
        if not token_data.get("created_at"):
            token_data["created_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        token_sets = self.get_data().setdefault("api_tokens", {}).setdefault("token_sets", [])
        # Prepend to the beginning
        token_sets.insert(0, token_data)
        # Limit max 30 tokens
        self.get_data()["api_tokens"]["token_sets"] = token_sets[:30]
        self.save()
        return True, "Thêm bộ token thành công."

    def update_token_set(self, token_id, update_data):
        token_sets = self.get_token_sets()
        for t in token_sets:
            if t.get("id") == token_id:
                for k, v in update_data.items():
                    if k in ("fetch_token", "app_transaction") and v:
                        t[k] = re.sub(r"[\s\r\n]+", "", str(v))
                    else:
                        t[k] = v
                self.save()
                return True, "Cập nhật token thành công."
        return False, "Không tìm thấy token."

    def toggle_token_set(self, token_id):
        token_sets = self.get_token_sets()
        for t in token_sets:
            if t.get("id") == token_id:
                t["active"] = not t.get("active", True)
                self.save()
                return True, t["active"]
        return False, "Không tìm thấy token."

    def delete_token_set(self, token_id):
        token_sets = self.get_token_sets()
        new_sets = [t for t in token_sets if t.get("id") != token_id]
        if len(new_sets) == len(token_sets):
            return False, "Không tìm thấy token để xóa."
        self.get_data()["api_tokens"]["token_sets"] = new_sets
        self.save()
        return True, "Đã xóa bộ token."

    def set_revenuecat_bearer(self, bearer_str):
        bearer_str = str(bearer_str or "").strip()
        if bearer_str and not bearer_str.lower().startswith("bearer "):
            bearer_str = f"Bearer {bearer_str}"
        self.get_data().setdefault("api_tokens", {})["revenuecat_bearer"] = bearer_str
        self.save()
        return True, "Cập nhật RevenueCat bearer thành công."

    def set_firebase_appcheck(self, token_str):
        self.get_data().setdefault("api_tokens", {})["firebase_appcheck"] = str(token_str).strip()
        self.save()
        return True, "Cập nhật Firebase AppCheck token thành công."

    def set_firebase_instance_id_token(self, token_str):
        self.get_data().setdefault("api_tokens", {})["firebase_instance_id_token"] = str(token_str).strip()
        self.save()
        return True, "Cập nhật Firebase Instance ID token thành công."

    def set_locket_bearer(self, token_str):
        bearer = str(token_str).strip()
        if bearer and not bearer.lower().startswith("bearer "):
            bearer = f"Bearer {bearer}"
        api_tokens = self.get_data().setdefault("api_tokens", {})
        api_tokens["locket_bearer"] = bearer
        try:
            import re, base64, json
            raw_jwt = re.sub(r"^Bearer\s+", "", bearer, flags=re.IGNORECASE).strip()
            parts = raw_jwt.split(".")
            if len(parts) >= 2:
                p = parts[1]
                p += "=" * ((4 - len(p) % 4) % 4)
                claims = json.loads(base64.urlsafe_b64decode(p).decode("utf-8", errors="ignore"))
                if claims.get("name"):
                    api_tokens["locket_account_name"] = claims["name"]
                if claims.get("email"):
                    api_tokens["locket_account_email"] = claims["email"]
                if claims.get("user_id") or claims.get("sub"):
                    api_tokens["locket_account_uid"] = claims.get("user_id") or claims.get("sub")
        except Exception:
            pass
        self.save()
        return True, "Cập nhật Locket Bearer token thành công."

    def set_locket_refresh_token(self, token_str):
        self.get_data().setdefault("api_tokens", {})["locket_refresh_token"] = str(token_str).strip()
        self.save()
        return True, "Cập nhật Locket Refresh token thành công."

    def refresh_locket_token(self):
        rf_token = self.get_data().get("api_tokens", {}).get("locket_refresh_token")
        if not rf_token:
            return None
        firebase_api_key = (
            os.getenv("FIREBASE_WEB_API_KEY")
            or self.get_data().get("api_tokens", {}).get("firebase_web_api_key")
            or ""
        ).strip()
        if not firebase_api_key:
            logger.warning("FIREBASE_WEB_API_KEY is not configured; cannot refresh Locket token.")
            return None
        try:
            import requests
            url = f"https://securetoken.googleapis.com/v1/token?key={firebase_api_key}"
            headers = {
                "X-Ios-Bundle-Identifier": "com.locket.Locket",
                "User-Agent": "Locket/2283 CFNetwork/3896.100.1.2.1 Darwin/27.0.0"
            }
            res = requests.post(
                url,
                headers=headers,
                data={"grant_type": "refresh_token", "refresh_token": rf_token},
                timeout=8
            )
            if res.ok:
                data = res.json()
                new_id_token = data.get("id_token")
                new_refresh = data.get("refresh_token")
                if new_id_token:
                    self.set_locket_bearer(new_id_token)
                if new_refresh:
                    self.set_locket_refresh_token(new_refresh)
                return new_id_token
        except Exception as e:
            print(f"[refresh_locket_token] Error: {e}")
        return None

    # Telegram
    def get_telegram_config(self):
        return self.get_data().get("telegram", {})

    def update_telegram(self, chat_id):
        tg = self.get_data().setdefault("telegram", {})
        tg.pop("bot_token", None)
        tg["chat_id"] = str(chat_id).strip()
        self.save()
        return True, "Cập nhật Telegram; Bot Token lấy từ TELEGRAM_BOT_TOKEN."

    # MobileConfig VIP (LocketGold.mobileconfig)
    def get_mobileconfig_filename(self):
        return self.get_data().get("mobileconfig", "LocketGold.mobileconfig")

    def get_mobileconfig_url(self):
        return "/download-config"

    # Popup Announcement
    def get_popup_announcement(self):
        data = self.get_data().get("popup_announcement")
        if not isinstance(data, dict):
            data = {}
        return {
            "enabled": bool(data.get("enabled", True)),
            "title": str(data.get("title", "🎉 THÔNG BÁO TỪ HỆ THỐNG")),
            "content": str(data.get("content", "Chào mừng bạn đến với DTH Services! Chúc bạn một ngày tốt lành.")),
            "updated_at": int(data.get("updated_at", time.time()))
        }

    def update_popup_announcement(self, enabled=None, title=None, content=None, action=None):
        data = self.get_data()
        ann = data.setdefault("popup_announcement", {})
        now_ts = int(time.time())
        if action == "clear":
            ann["content"] = ""
            ann["enabled"] = False
            ann["updated_at"] = now_ts
        elif action == "toggle":
            ann["enabled"] = not ann.get("enabled", False)
            ann["updated_at"] = now_ts
        else:
            if enabled is not None:
                ann["enabled"] = bool(enabled)
            if title is not None:
                ann["title"] = str(title).strip()
            if content is not None:
                ann["content"] = str(content).strip()
            ann["updated_at"] = now_ts
        self.save()
        return ann


# Singleton instance
config_manager = ConfigManager()

def load_config():
    return config_manager.load()

def save_config(cfg=None, sync_github=False):
    if isinstance(cfg, dict):
        config_manager._data = cfg
    return config_manager.save(sync_github=sync_github)

def _cm_save_config(self, cfg=None, sync_github=False):
    if isinstance(cfg, dict):
        self._data = cfg
    return self.save(sync_github=sync_github)

ConfigManager.load_config = lambda self: self.load()
ConfigManager.save_config = _cm_save_config
