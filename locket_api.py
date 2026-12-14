import base64
import json
import os
import re
import sys
import threading
import time
import requests
from services.http_pool import pooled_get, pooled_post
from config_manager import config_manager

_PROFILE_CACHE_LOCK = threading.Lock()
_LOCKET_RESOLVE_TIMEOUT = (2.0, 4.0)
_LOCKET_RPC_TIMEOUT = 5
_LOCKET_OVERALL_BUDGET_SEC = 10.0


def _decode_jwt_payload(token_str):
    """Decode JWT payload (part 2) without verifying signature to inspect exp claim."""
    if not token_str or not isinstance(token_str, str):
        return None
    parts = token_str.strip().split(".")
    if len(parts) < 2:
        return None
    try:
        payload_b64 = parts[1]
        remainder = len(payload_b64) % 4
        if remainder > 0:
            payload_b64 += "=" * (4 - remainder)
        decoded_bytes = base64.urlsafe_b64decode(payload_b64)
        return json.loads(decoded_bytes.decode("utf-8", errors="replace"))
    except Exception:
        return None


def safe_print(*args, **kwargs):
    """Safely prints to stdout without raising UnicodeEncodeError on Windows.
    On Vercel Serverless, suppress verbose info prints to preserve Vercel log quota."""
    if os.environ.get("VERCEL") == "1":
        msg = " ".join(str(a) for a in args)
        if not any(k in msg for k in ["[Error", "[ERROR", "Exception", "[!]", "CRITICAL", "Warning"]):
            return
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        try:
            safe_args = [
                str(a).encode(sys.stdout.encoding or "utf-8", errors="replace")
                       .decode(sys.stdout.encoding or "utf-8")
                for a in args
            ]
            print(*safe_args, **kwargs)
        except Exception:
            pass


class LocketAPIError(RuntimeError):
    def __init__(self, status_code, message):
        self.status_code = status_code
        super().__init__(message)

def clean_locket_username(val):
    """
    Tự động chuẩn hóa username Locket:
    Nếu khách dán cả link (@https://locket.cam/tolatduong, https://locket.cam/tolatduong, v.v.),
    hàm sẽ tự động trích xuất chỉ phần username (tolatduong) và loại bỏ toàn bộ link thừa.
    """
    if not val:
        return ""
    s = str(val).strip()

    # 1. Trích xuất username từ link locket.cam hoặc locket.camera ở bất kỳ đâu trong chuỗi
    link_match = re.search(r'(?:https?:\/\/)?(?:www\.)?locket\.(?:cam|camera)\/(?:[^\s\/?#]+\/)*([a-zA-Z0-9_.-]+)', s, re.IGNORECASE)
    if link_match:
        extracted = link_match.group(1).lstrip("@")
        if extracted.lower() not in ("u", "user", "friend", "invite", "share"):
            return extracted

    # 2. Xóa các tiền tố @, giao thức http/https, tên miền, query params, slashes
    s = re.sub(r"^@+", "", s).strip()
    s = re.sub(r"^[a-zA-Z0-9+.-]+://", "", s)
    s = re.sub(r"^(?:www\.)?locket\.(?:cam|camera)/?", "", s, flags=re.IGNORECASE)
    s = s.split("?")[0].split("#")[0].strip()
    if "/" in s:
        segments = [seg for seg in s.split("/") if seg.strip()]
        if segments:
            s = segments[-1]

    s = re.sub(r"^@+", "", s).strip()
    s = re.sub(r"[^A-Za-z0-9_.-]", "", s)
    return s


PROFILE_CACHE_FILE = (
    "/tmp/profile_cache.json"
    if os.environ.get("VERCEL")
    else os.path.join(os.path.dirname(__file__), "profile_cache.json")
)


def _load_profile_cache():
    if not os.path.exists(PROFILE_CACHE_FILE):
        return {}
    try:
        with open(PROFILE_CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_profile_cache(cache):
    try:
        with open(PROFILE_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
    except Exception as e:
        safe_print(f"[_save_profile_cache] Error: {e}")


def get_cached_profile(username):
    if not username:
        return None
    with _PROFILE_CACHE_LOCK:
        cache = _load_profile_cache()
        item = cache.get(username.strip().lstrip("@").lower())
        return dict(item) if isinstance(item, dict) else None


def set_cached_profile(username, profile):
    if not username or not profile:
        return
    username_key = clean_locket_username(username).lower()
    if not username_key:
        return
    profile_copy = dict(profile)
    if profile_copy.get("username"):
        profile_copy["username"] = clean_locket_username(profile_copy["username"])
    with _PROFILE_CACHE_LOCK:
        cache = _load_profile_cache()
        existing = cache.get(username_key, {})
        merged = existing.copy() if isinstance(existing, dict) else {}
        for k, v in profile_copy.items():
            if v not in (None, "") or k not in merged:
                merged[k] = v
        cache[username_key] = merged
        _save_profile_cache(cache)


class LocketAPI:
    def __init__(self, token=None):
        self.token = token

    def resolve_profile(self, username, timeout=None):
        """Resolve a Locket username to its UID and public profile picture with bounded serverless timeout."""
        if not username:
            return None
        username = username.strip().lstrip("@")
        if not username:
            return None

        url = f"https://locket.cam/{username}"
        headers = {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
            "Accept": "text/html",
        }

        def extract_uid(text):
            if not text:
                return None
            match = re.search(r"/invites/([A-Za-z0-9]{28})", text)
            if match:
                return match.group(1)
            link_match = re.search(r"link=([^\s\"'>]+)", text)
            if link_match:
                try:
                    decoded = link_match.group(1).replace("%3A", ":").replace("%2F", "/")
                    decoded_match = re.search(r"/invites/([A-Za-z0-9]{28})", decoded)
                    if decoded_match:
                        return decoded_match.group(1)
                except Exception:
                    pass
            return None

        def extract_pic(text):
            if not text:
                return None
            match = re.search(
                r"(https://cdn2\.locketcamera\.com/[^\"'\s]+?profile_pic\.(?:webp|png|jpg|jpeg)\?[^\"'\s]+)",
                text,
            )
            if match:
                return match.group(1).replace("&amp;", "&")
            return None

        req_timeout = timeout if timeout is not None else _LOCKET_RESOLVE_TIMEOUT
        try:
            response = pooled_get(url, headers=headers, allow_redirects=True, requests_mod=requests, timeout=req_timeout)
        except Exception as e:
            safe_print(f"[resolve_profile] Network error for {username}: {e}")
            return None

        html = response.text
        uid = extract_uid(str(response.url)) or extract_uid(html)
        if not uid:
            return None

        return {"uid": uid, "profile_picture_url": extract_pic(html)}

    def resolve_uid(self, username, max_seconds=None):
        """Helper returning only the UID string with robust multi-layer resolution within bounded time budget."""
        if not username:
            return None
        clean = str(username).strip().lstrip("@")
        if not clean:
            return None

        budget = float(max_seconds if max_seconds is not None else _LOCKET_OVERALL_BUDGET_SEC)
        deadline = time.monotonic() + max(2.0, budget)

        # 1. Direct Firebase UID check (Firebase UIDs are 28 alphanumeric characters)
        if re.match(r"^[A-Za-z0-9_-]{28}$", clean):
            return clean

        # 2. Check local profile cache
        try:
            cached = get_cached_profile(clean)
            if cached and cached.get("uid"):
                return cached["uid"]
        except Exception:
            pass

        # 3. Fast check via resolve_profile (locket.cam scraper)
        try:
            rem = max(1.5, min(6.0, deadline - time.monotonic()))
            profile = self.resolve_profile(clean, timeout=(min(3.0, rem), rem))
            if profile and profile.get("uid"):
                return profile["uid"]
        except Exception:
            pass

        # 4. Comprehensive fallback via get_full_profile (RPC + CTV resolvers), skipping duplicate scrape
        remaining = deadline - time.monotonic()
        if remaining > 1.5:
            try:
                full_prof = self.get_full_profile(clean, max_seconds=remaining, _skip_locket_cam_scrape=True)
                if full_prof and full_prof.get("uid"):
                    return full_prof["uid"]
            except Exception:
                pass

        return None

    def _call_locket_rpc(self, endpoint, payload, locket_bearer, appcheck="", iid_token="", timeout=None):
        """Helper to call api.locketcamera.com RPC endpoints with bounded curl + requests fallback."""
        import subprocess
        import shutil

        if not locket_bearer.lower().startswith("bearer "):
            locket_bearer = f"Bearer {locket_bearer}"

        rpc_budget = max(2.0, float(timeout if timeout is not None else _LOCKET_RPC_TIMEOUT))
        rpc_deadline = time.monotonic() + rpc_budget
        url = f"https://api.locketcamera.com/{endpoint.lstrip('/')}"
        headers = {
            "Accept": "*/*",
            "Authorization": locket_bearer,
            "Content-Type": "application/json",
            "Accept-Language": "vi-VN,vi;q=0.9",
            "User-Agent": "com.locket.Locket/2.68.0 iPhone/27.0.1 hw/iPhone13_4",
            "baggage": (
                "sentry-environment=production,"
                "sentry-public_key=78fa64317f434fd89d9cc728dd168f50,"
                "sentry-release=com.locket.Locket%402.68.0%2B2523,"
                "sentry-trace_id=4cda56e002c94bacb835f7a65a321b0d"
            ),
            "sentry-trace": "4cda56e002c94bacb835f7a65a321b0d-44355e82c53a45c4-0",
        }
        if appcheck:
            headers["X-Firebase-AppCheck"] = appcheck
        if iid_token:
            headers["firebase-instance-id-token"] = iid_token

        body_str = json.dumps(payload, ensure_ascii=False)
        curl_bin = shutil.which("curl.exe") or shutil.which("curl")
        jdata = None

        if curl_bin:
            curl_max_s = max(2, int(round(rpc_budget)))
            curl_cmd = [
                curl_bin, "-s",
                "--connect-timeout", "2",
                "--max-time", str(curl_max_s),
                url,
                "-H", f"authorization: {locket_bearer}",
                "-H", "content-type: application/json",
                "-H", "accept: */*",
                "-H", "accept-language: vi-VN,vi;q=0.9",
                "-H", "user-agent: com.locket.Locket/2.68.0 iPhone/27.0.1 hw/iPhone13_4",
                "-H", f"baggage: {headers['baggage']}",
                "-H", f"sentry-trace: {headers['sentry-trace']}",
                "--data-raw", body_str,
            ]
            if appcheck:
                curl_cmd.extend(["-H", f"x-firebase-appcheck: {appcheck}"])
            if iid_token:
                curl_cmd.extend(["-H", f"firebase-instance-id-token: {iid_token}"])
            try:
                proc = subprocess.run(
                    curl_cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=rpc_budget + 1.0,
                )
                if proc.returncode == 0:
                    from services.partner_http import safe_parse_json_response
                    curl_resp = type("_CurlProcResp", (), {
                        "status_code": 200,
                        "text": proc.stdout or "",
                        "headers": {},
                        "url": url,
                    })()
                    ok_c, parsed_c, _ = safe_parse_json_response(
                        curl_resp,
                        partner_name="Locket",
                        url=url,
                        secret_values=(locket_bearer, appcheck, iid_token),
                    )
                    jdata = parsed_c if ok_c else None
            except Exception:
                pass

        if not jdata and time.monotonic() < rpc_deadline:
            rem_http = max(1.5, rpc_deadline - time.monotonic())
            try:
                res = pooled_post(
                    url,
                    headers=headers,
                    data=body_str.encode("utf-8"),
                    requests_mod=requests,
                    timeout=(min(2.0, rem_http), rem_http),
                )
                from services.partner_http import safe_parse_json_response
                ok_j, parsed_j, _ = safe_parse_json_response(
                    res,
                    partner_name="Locket",
                    url=url,
                    secret_values=(locket_bearer, appcheck, iid_token),
                )
                jdata = parsed_j if ok_j else None
            except Exception:
                pass

        return jdata

    def get_full_profile(self, username, max_seconds=None, _skip_locket_cam_scrape=False):
        """Get full profile info for a username with real Locket display name within bounded Vercel time budget."""
        if not username:
            return None
        clean_user = clean_locket_username(username)
        if not clean_user:
            return None

        budget = float(max_seconds if max_seconds is not None else _LOCKET_OVERALL_BUDGET_SEC)
        deadline = time.monotonic() + max(2.0, budget)

        # 1. Check local profile cache first
        cached = get_cached_profile(clean_user) or {}
        display_name = (cached.get("display_name") or cached.get("displayName") or "").strip()
        first_name = (cached.get("first_name") or "").strip()
        last_name = (cached.get("last_name") or "").strip()
        uid = (cached.get("uid") or "").strip()
        pic = cached.get("profile_picture_url") or cached.get("avatarUrl")
        badge = cached.get("badge")
        real_username = cached.get("username") or clean_user

        # 2. Direct Locket API lookup if locket_bearer is configured
        tokens = config_manager.get_api_tokens()
        locket_bearer = (tokens.get("locket_bearer") or "").strip()
        appcheck = (tokens.get("firebase_appcheck") or "").strip()
        iid_token = (
            tokens.get("firebase_instance_id_token")
            or os.environ.get("FIREBASE_INSTANCE_ID_TOKEN", "")
        ).strip()

        # Proactively check if locket_bearer JWT is expired
        if locket_bearer:
            raw_jwt = re.sub(r"^Bearer\s+", "", locket_bearer, flags=re.IGNORECASE).strip()
            jwt_payload = _decode_jwt_payload(raw_jwt) or {}
            if jwt_payload.get("exp") and int(jwt_payload["exp"]) < (time.time() + 30):
                new_token = config_manager.refresh_firebase_auth_token()
                if new_token:
                    locket_bearer = f"Bearer {new_token}"

        # Check if firebase_appcheck JWT is already expired; if expired, omit it first
        active_appcheck = appcheck
        if appcheck:
            ac_payload = _decode_jwt_payload(appcheck) or {}
            if ac_payload.get("exp") and int(ac_payload["exp"]) < time.time():
                active_appcheck = ""

        def parse_user_obj(jdata):
            if not jdata or not isinstance(jdata, dict) or jdata.get("error"):
                return None
            res_obj = jdata.get("result") or {}
            if isinstance(res_obj, dict) and isinstance(res_obj.get("data"), dict):
                return res_obj.get("data")
            if isinstance(res_obj, dict) and res_obj.get("uid"):
                return res_obj
            if isinstance(jdata.get("data"), dict) and jdata["data"].get("uid"):
                return jdata["data"]
            return None

        if locket_bearer:
            try:
                rpc_payload = {
                    "data": {
                        "username": clean_user,
                        "analytics": {
                            "platform": "ios",
                            "amplitude": {
                                "device_id": "562923EB-8B4F-4FD6-AFAE-867625AF5D92",
                                "session_id": {
                                    "@type": "type.googleapis.com/google.protobuf.Int64Value",
                                    "value": str(int(time.time() * 1000)),
                                },
                            },
                            "experiments": {
                                "flag_18": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "1203"},
                                "flag_7": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "802"},
                                "flag_10": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "505"},
                                "flag_15": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "5010"},
                                "flag_5": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "400"},
                                "flag_14": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "502"},
                                "flag_4": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "43"},
                                "flag_25": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "1615022162"},
                                "flag_9": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "21"},
                                "flag_22": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "1203"},
                                "flag_16": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "521"},
                                "flag_8": {"@type": "type.googleapis.com/google.protobuf.Int64Value", "value": "29"},
                            },
                            "installation_id": iid_token.split(":")[0],
                            "google_analytics": {
                                "app_instance_id": "BB6E194810104617A608015EAF002F32"
                            },
                            "ios_version": "2.68.0.2523",
                        },
                    }
                }

                jdata = self._call_locket_rpc(
                    "getUserByUsername",
                    rpc_payload,
                    locket_bearer,
                    active_appcheck,
                    iid_token,
                    timeout=min(_LOCKET_RPC_TIMEOUT, max(2.0, deadline - time.monotonic())),
                )

                # Retry without AppCheck or after refreshing Bearer token on error (if budget permits)
                if (not jdata or (isinstance(jdata, dict) and jdata.get("error"))) and (deadline - time.monotonic()) > 2.0:
                    err_status = (jdata or {}).get("error", {}).get("status", "")
                    if err_status in ("UNAUTHENTICATED", "PERMISSION_DENIED") or not jdata:
                        new_token = config_manager.refresh_firebase_auth_token()
                        if new_token:
                            locket_bearer = f"Bearer {new_token}"
                        jdata = self._call_locket_rpc(
                            "getUserByUsername",
                            rpc_payload,
                            locket_bearer,
                            "",
                            iid_token,
                            timeout=min(_LOCKET_RPC_TIMEOUT, max(2.0, deadline - time.monotonic())),
                        )

                user_data = parse_user_obj(jdata)
                if user_data and user_data.get("uid"):
                    uid = user_data["uid"]
                    first_name = (user_data.get("first_name") or "").strip()
                    last_name = (user_data.get("last_name") or "").strip()
                    combined = f"{first_name} {last_name}".strip()
                    raw_dn = (user_data.get("display_name") or user_data.get("name") or "").strip()
                    display_name = raw_dn or combined or first_name or last_name or display_name
                    pic = user_data.get("profile_picture_url") or pic
                    badge = user_data.get("badge") or badge
                    real_username = user_data.get("username") or real_username
            except Exception as e:
                safe_print(f"[get_full_profile] direct Locket API error: {e}")

        # 3. Query external CTV/Locket userinfo resolvers if real name is still needed
        is_real_name = display_name and display_name.lower() != clean_user.lower()
        if not is_real_name or not uid or not pic:
            lookup_urls = [
                f"https://ctv.nodns.vn/api/v1/userinfo?user={clean_user}",
                f"https://locketgold.vn/api/v1/userinfo?user={clean_user}",
                f"https://locketgold.shop/api/v1/ctv/userinfo?user={clean_user}",
            ]
            user_not_found = False
            for url in lookup_urls:
                if user_not_found or time.monotonic() >= deadline:
                    break
                rem_ctv = max(1.0, min(3.0, deadline - time.monotonic()))
                try:
                    res = pooled_get(
                        url,
                        requests_mod=requests,
                        timeout=(min(2.0, rem_ctv), rem_ctv),
                        headers={
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                            "Accept": "application/json"
                        },
                    )
                    if res.status_code == 404:
                        user_not_found = True
                        break
                    if res.ok:
                        from services.partner_http import safe_parse_json_response
                        ok_j, parsed_d, _ = safe_parse_json_response(res, partner_name="Locket Profile", url=url)
                        d = parsed_d if (ok_j and isinstance(parsed_d, dict)) else {}
                        if d.get("status") == "error" and d.get("code") == 404:
                            user_not_found = True
                            break
                        raw_dn = (d.get("displayName") or d.get("full_name") or d.get("name") or "").strip()
                        raw_fn = (d.get("first_name") or "").strip()
                        raw_ln = (d.get("last_name") or "").strip()
                        raw_uid = (d.get("uid") or "").strip()
                        raw_pic = d.get("avatarUrl") or d.get("profile_picture_url")
                        raw_badge = d.get("badge")

                        if raw_uid and not uid:
                            uid = raw_uid
                        if raw_pic and not pic:
                            pic = raw_pic
                        if raw_badge and not badge:
                            badge = raw_badge
                        if raw_fn or raw_ln:
                            first_name = raw_fn or first_name
                            last_name = raw_ln or last_name

                        if raw_dn and raw_dn.lower() != clean_user.lower():
                            display_name = raw_dn
                            if not first_name:
                                first_name = raw_dn
                            break
                except requests.exceptions.Timeout:
                    pass
                except Exception as e:
                    safe_print(f"[get_full_profile] lookup error for {url}: {e}")

        # 4. Fallback resolve via locket.cam scraper if UID or avatar is still missing
        if (not uid or not pic) and not _skip_locket_cam_scrape and (deadline - time.monotonic()) > 1.5:
            rem_scrape = max(1.5, min(5.0, deadline - time.monotonic()))
            profile = self.resolve_profile(clean_user, timeout=(min(2.5, rem_scrape), rem_scrape))
            if profile:
                uid = uid or profile.get("uid")
                pic = pic or profile.get("profile_picture_url")

        # 5. If UID is resolved (from locket.cam/cache) but display_name is still missing, call fetchUserV2 by UID
        if uid and (not display_name or display_name.lower() == clean_user.lower()) and locket_bearer and (deadline - time.monotonic()) > 1.5:
            try:
                jdata_v2 = self._call_locket_rpc(
                    "fetchUserV2",
                    {"data": {"user_uid": uid}},
                    locket_bearer,
                    active_appcheck,
                    iid_token,
                    timeout=min(_LOCKET_RPC_TIMEOUT, max(2.0, deadline - time.monotonic())),
                )
                user_v2 = parse_user_obj(jdata_v2)
                if user_v2:
                    first_name = (user_v2.get("first_name") or first_name or "").strip()
                    last_name = (user_v2.get("last_name") or last_name or "").strip()
                    combined = f"{first_name} {last_name}".strip()
                    display_name = (user_v2.get("display_name") or combined or first_name or last_name or display_name).strip()
                    pic = user_v2.get("profile_picture_url") or pic
                    badge = user_v2.get("badge") or badge
                    real_username = user_v2.get("username") or real_username
            except Exception as e:
                safe_print(f"[get_full_profile] fetchUserV2 fallback error: {e}")

        if not uid:
            return None

        if not pic:
            pic = (
                f"https://firebasestorage.googleapis.com:443/v0/b/locket-img/o/"
                f"users%2F{uid}%2Fpublic%2Fprofile_pic.webp?alt=media"
            )

        if pic and ":443" in pic:
            pic = pic.replace(".googleapis.com:443", ".googleapis.com")

        if not display_name:
            if first_name or last_name:
                display_name = f"{first_name} {last_name}".strip() or first_name or last_name

        profile_data = {
            "uid": uid,
            "first_name": first_name,
            "last_name": last_name,
            "display_name": display_name,
            "profile_picture_url": pic,
            "username": clean_locket_username(real_username),
            "badge": badge,
        }

        if (display_name and display_name.lower() != clean_user.lower()) or uid:
            set_cached_profile(clean_user, profile_data)

        return profile_data


def get_mobileconfig_profile(log_callback=None, username=None):
    """Cung cấp cấu hình VIP LocketGold_DNS.mobileconfig chống quét triệt để."""
    if log_callback:
        log_callback(f"[MobileConfig] Cấp cấu hình VIP LocketGold_DNS.mobileconfig cho @{username or 'khách hàng'}")
    else:
        safe_print(f"[MobileConfig] Cấp cấu hình VIP LocketGold_DNS.mobileconfig cho @{username or 'khách hàng'}")
    return "LocketGold_dth206", "/download-config"


