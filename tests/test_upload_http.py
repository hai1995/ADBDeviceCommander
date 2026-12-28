"""本机回环二进制上传通道（backend.upload_http）回归测试。

核心诉求：拖拽上传慢的根因是 base64 + pywebview JSON 桥（实测 140MB / 54.5s）。
本通道让浏览器把二进制分片直接 POST 到 127.0.0.1 随机端口，后端与 base64 通道
共用 _accept_upload_part，因此只测「传输层」与「安全边界」，push 语义沿用既有单测。
"""
import json
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from backend.upload_http import MAX_PART_BYTES, UploadHTTPServer


def _post(url, data, headers=None, token=None):
    u = url + "/upload" + (("?token=" + token) if token is not None else "")
    req = urllib.request.Request(u, data=data, method="POST", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8")), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8")), dict(e.headers)


def test_loopback_binary_upload_reassembles_and_triggers_push(monkeypatch):
    """两片二进制 POST 追加到同一 part，最后一片只派发一次 adb push。"""
    parts = []
    scratch = Path(__file__).parent / "_upload_http_scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(scratch))
    def handle(serial, name, remote, tid, index, total, data):
        parts.append((serial, name, remote, tid, int(index), int(total), data))
        nxt = int(index) + 1
        return {"ok": True, "task_id": tid, "next": nxt, "done": nxt == int(total)}

    srv = UploadHTTPServer(handle)
    try:
        assert srv.url() == "", "惰性启动：未 start 前不返回地址"
        url = srv.start()
        assert url.startswith("http://127.0.0.1:") and srv.start() == url, "幂等启动"
        ep = srv.endpoint()
        assert ep["url"] == url and len(ep["token"]) >= 16

        h = {"X-ADC-Serial": "S1", "X-ADC-Name": "a.bin",
             "X-ADC-Remote": "/sdcard/a.bin", "X-ADC-Task": "t1"}
        code, r1, _ = _post(url, b"hello ", dict(h, **{"X-ADC-Index": "0", "X-ADC-Total": "2"}),
                            ep["token"])
        assert code == 200 and r1["next"] == 1 and not r1.get("done"), r1
        code, r2, _ = _post(url, b"world", dict(h, **{"X-ADC-Index": "1", "X-ADC-Total": "2"}),
                            ep["token"])
        assert code == 200 and r2["done"] is True, r2
        assert [p[6] for p in parts] == [b"hello ", b"world"]
        assert parts[0][:4] == ("S1", "a.bin", "/sdcard/a.bin", "t1")
    finally:
        srv.stop()
        for f in scratch.glob("*"):
            f.unlink(missing_ok=True)
        scratch.rmdir()


def test_upload_http_token_and_origin_guards():
    """错误 token / 非 /upload 路径 / 超限分片一律拒绝，OPTIONS 带 CORS。"""
    seen = []
    srv = UploadHTTPServer(lambda *a: seen.append(a) or {"ok": True})
    try:
        url = srv.start()
        tok = srv.endpoint()["token"]
        code, r, _ = _post(url, b"abc", token="wrong-token")
        assert code == 403 and r["reason"] == "bad_token" and not seen, r
        code, r, _ = _post(url, b"abc")
        assert code == 403 and not seen, r
        req = urllib.request.Request(url + "/other?token=" + tok, data=b"abc", method="POST")
        try:
            urllib.request.urlopen(req, timeout=5)
            assert False, "非 /upload 路径应 404"
        except urllib.error.HTTPError as e:
            assert e.code == 404
        code, r, _ = _post(url, b"x" * (MAX_PART_BYTES + 1), token=tok)
        assert code == 413 and r["reason"] == "part_too_large" and not seen, r

        opt = urllib.request.Request(url + "/upload", method="OPTIONS",
                                     headers={"Origin": "null"})
        with urllib.request.urlopen(opt, timeout=5) as resp:
            assert resp.status == 204
            assert resp.headers.get("Access-Control-Allow-Origin") == "null"
            assert "X-ADC-Task" in (resp.headers.get("Access-Control-Allow-Headers") or "")
        assert not seen, "预检不得触发分片写入"
    finally:
        srv.stop()


def test_webapi_endpoint_and_shared_part_handler(monkeypatch, tmp_path):
    """WebApi.file_upload_endpoint() 启动服务；二进制通道与 base64 通道共用落盘逻辑。"""
    from backend.controller import WebApi

    api = WebApi(auto_update=False)
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    captured = []

    def fake_push(serial, do_fn, local, remote, tid, *args, **kw):
        captured.append((local, remote, Path(local).read_bytes()))
        return {"ok": True}

    monkeypatch.setattr(api, "_file_op", fake_push)
    try:
        ep = api.file_upload_endpoint()
        assert ep["url"].startswith("http://127.0.0.1:") and ep["token"]
        assert api._upload_http.start() == ep["url"]
        h = {"X-ADC-Serial": "S1", "X-ADC-Name": "mix.bin",
             "X-ADC-Remote": "/sdcard/mix.bin", "X-ADC-Task": "mix1"}
        code, r1, _ = _post(ep["url"], b"binary-", dict(h, **{"X-ADC-Index": "0",
                                                             "X-ADC-Total": "2"}), ep["token"])
        assert code == 200 and r1.get("next") == 1, r1
        # 第二片走既有 base64 通道：两端共用同一个 part 文件，内容必须严丝合缝拼上。
        import base64
        r2 = api.file_upload_chunk("S1", "mix.bin", "/sdcard/mix.bin", "mix1", 1, 2,
                                   base64.b64encode(b"base64").decode("ascii"))
        assert r2.get("done") is True, r2
        assert len(captured) == 1 and captured[0][2] == b"binary-base64", captured
        assert captured[0][1] == "/sdcard/mix.bin"
    finally:
        api.shutdown()
