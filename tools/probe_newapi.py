#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""新版 API（官方 2.6.3 / versionCode 205）协议探测工具。

依据 `api_sec.json`（schema fkzt-api-spec/1.0）实现统一传输层：
  - 公共参数（api_key=d5f020… / app_v=2.6.3 / app_c=205 / sign_algorithm=hamc-sha256）
  - api_sig = HMAC-SHA256(key = salt, data = 字典序 k+v)，salt = 静态盐 + loginToken
  - 加密登录（RSA-PKCS1 包 AES-256-GCM 信封）+ encryptedAccount 响应解密

实测结论（2026-12-24）见 API_RESEARCH.md 第二十一节：
  * 静态盐用**旧版**那串仍然通过（新盐被服务端判「非法请求2」）：
      ffe5688f23c50f1621bec974d5f997eac109702588c70cd22ec77668983f2d66
  * 表单 / JSON 两种 Content-Type 都接受
  * 登录一次即可拿到 loginToken / tokenSeed / mid / unionid / openid

用法（凭据只走环境变量，不写任何会话文件）：
    FKST_PHONE=1xxxxxxxxxx FKST_PASSWORD=xxxxxx python tools/probe_newapi.py --login
    FKST_PHONE=... FKST_PASSWORD=... python tools/probe_newapi.py --probe
"""
import argparse
import base64
import gzip
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE_URL = "https://api.yaerxing.com/"

API_KEY = "d5f020b1acab8d83cba6953ad01633ba"
APPID = "wx2bd42ba7f4c547f5"
APP_V = "2.6.3"
APP_C = "205"

# 实测仍被服务端接受的静态盐（旧 APK 的 gen16 值；api_sec.json 里的「新盐」被拒）
STATIC_SALT = "ffe5688f23c50f1621bec974d5f997eac109702588c70cd22ec77668983f2d66"

VERIFICATION_PUB_PEM = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA05pCoeSHZ1m+2dklWxh9\n"
    "UbuDfzusCf23oa3HzX8DxgckOZBBEKvxxlWK8Jn2tEijhma7AjP20AM79nEIVmyk\n"
    "s+CXiqHL9Ct8Tvh4OpsvFu3v+U4zQ1Q34UWxHHI6JC5dOv+B6PMqaFdWAtr6bMSR\n"
    "u69lFbMCYucth/scV6YDTxc06gSknufnaSoC1v/7knuKg7XL8gjAqMQsttGmnCYn\n"
    "3biE3ZwJIPygJB3i7mjves7nIksTgeU7EdX54Cja9AmREcU3aWnbWCs7w9LBaqWr\n"
    "WAfRryXYCOuWO3eT4WJje9BN+7zNXeYxSLBJf+sPB+w1M/wd/BYyF1P0kvwlP/NY\n"
    "swIDAQAB\n"
    "-----END PUBLIC KEY-----"
)


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _ub64(s: str) -> bytes:
    return base64.b64decode(s)


class NewApiSession:
    """新版协议会话（内存态）。"""

    def __init__(self):
        self.account: dict = {}
        self.phone: str = ""
        self.dev_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.dev_pub_b64 = _b64(self.dev_key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))

    # ------------------------------------------------------------ 公共参数
    def common(self, extra=None, with_device=True):
        a = self.account
        p = {
            "api_key": API_KEY,
            "call_id": str(int(time.time() * 1000)),
            "platform_id": "2",
            "app_v": APP_V,
            "app_c": APP_C,
            "appid": APPID,
            "mid": str(a.get("mid", "1") or "1"),
            "unionid": str(a.get("unionid", "guest") or "guest"),
            "openid": str(a.get("openid", "guest") or "guest"),
            "token_seed": str(a.get("tokenSeed", "") or ""),
            "device_token": str(a.get("deviceToken", "") or ""),
            "oam": "0",
            "sign_algorithm": "hamc-sha256",
            "channel": "normal",
            "device_imei": "2e87169336ceebac4fb541ba82dda677",
        }
        if with_device:
            p.update({"rom": "OPPO", "brand": "OPPO", "model": "PJJ110", "os_v": "29"})
        if extra:
            p.update({k: str(v) for k, v in extra.items()})
        return p

    def salt(self) -> str:
        return STATIC_SALT + str(self.account.get("loginToken", "") or "")

    @staticmethod
    def sign(params, salt, sign_all=True):
        if sign_all:
            items = [(k, v) for k, v in params.items()
                     if k != "api_sig" and not k.startswith("_")]
        else:
            items = [(k, params.get(k, "")) for k in ("openid", "api_key", "call_id")]
        concat = "".join(k + str(v) for k, v in sorted(items))
        return hmac.new(salt.encode(), concat.encode(), hashlib.sha256).hexdigest()

    # ------------------------------------------------------------ 信封加密
    def encrypt_payload(self, payload: str):
        ver_pub = serialization.load_pem_public_key(VERIFICATION_PUB_PEM.encode())
        aes_key = os.urandom(32)
        nonce = os.urandom(12)
        enc_key = ver_pub.encrypt(aes_key, padding.PKCS1v15())
        ct = AESGCM(aes_key).encrypt(nonce, payload.encode("utf-8"), None)
        return {
            "public_key": self.dev_pub_b64,
            "encrypt_aes_key": _b64(enc_key),
            "encrypt_data": _b64(nonce + ct),
        }

    def decrypt_account(self, env):
        key = self.dev_key.decrypt(_ub64(env["key"]), padding.PKCS1v15())
        iv = _ub64(env["iv"])
        ct = _ub64(env["ciphertext"])
        tag = _ub64(env.get("tag", ""))
        return json.loads(AESGCM(key).decrypt(iv, ct + tag, None).decode("utf-8"))

    # ------------------------------------------------------------ 请求
    def call(self, name, extra=None, sign_all=True, transport="form", expect_dict=True):
        params = self.common(extra)
        params["api_sig"] = self.sign(params, self.salt(), sign_all)
        url = BASE_URL if name.startswith("http") else BASE_URL + name
        if transport == "json":
            data = json.dumps(params, ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        else:
            data = urllib.parse.urlencode(params).encode("utf-8")
            ctype = "application/x-www-form-urlencoded; charset=UTF-8"
        req = urllib.request.Request(url, data=data, headers={
            "Content-Type": ctype,
            "Accept": "application/json",
            "User-Agent": "android",
            "Accept-Encoding": "gzip",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip" and len(raw) >= 2:
                    raw = gzip.decompress(raw)
                text = raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
        try:
            return json.loads(text)
        except Exception:
            return {"_raw": text[:300]}

    # ------------------------------------------------------------ 登录
    def login(self, phone, password):
        self.phone = phone
        payload = json.dumps({"phone_number": phone, "password": password}, ensure_ascii=False)
        params = self.common()
        params.update(self.encrypt_payload(payload))
        params["api_sig"] = self.sign(params, STATIC_SALT)
        data = urllib.parse.urlencode(params).encode("utf-8")
        req = urllib.request.Request(BASE_URL + "YEXAccountLoginByPhoneNumber", data=data, headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Accept": "application/json", "User-Agent": "android", "Accept-Encoding": "gzip",
        })
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding", "").lower() == "gzip":
                raw = gzip.decompress(raw)
            body = json.loads(raw.decode("utf-8"))
        if body.get("res") != 0:
            raise RuntimeError(f"login failed: {body}")
        self.account = self.decrypt_account(body["encryptedAccount"])
        return self.account


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true", help="登录并打印账号字段（脱敏）")
    ap.add_argument("--probe", action="store_true", help="探测一批只读端点")
    ap.add_argument("--transport", default="form", choices=["form", "json"])
    args = ap.parse_args()

    sess = NewApiSession()
    phone = os.environ.get("FKST_PHONE", "")
    pwd = os.environ.get("FKST_PASSWORD", "")
    if not (phone and pwd):
        print("需要环境变量 FKST_PHONE / FKST_PASSWORD")
        return
    acc = sess.login(phone, pwd)
    if args.login:
        masked = {k: (v[:10] + "…" if isinstance(v, str) and len(v) > 10 else v)
                  for k, v in acc.items()}
        print("login ok, fields:", sorted(acc.keys()))
        print(json.dumps(masked, ensure_ascii=False, indent=1))
    if args.probe:
        for name, extra in [
            ("GetSTParams", None),
            ("YEXGetData", {"all_black_member": "1"}),
            ("YEXGetTotal", {"system_version": "29", "public_key": sess.dev_pub_b64,
                              "width": "1080", "height": "2400", "modetype": "0"}),
            ("GetSTMyData5", {"all_black_member": "1"}),
            ("STMedalDetails", {"page": "0", "tab": "1", "ct": "20"}),
            ("YEXGetNotices", {"page": "0", "type": "0"}),
            ("GetSTNotices", {"page": "0", "type": "0"}),
            ("ExchangeSTCoin", {"count": "1"}),
        ]:
            body = sess.call(name, extra, transport=args.transport)
            s = json.dumps(body, ensure_ascii=False)
            print(f"{name:16s} -> {s[:260]}")


if __name__ == "__main__":
    main()
