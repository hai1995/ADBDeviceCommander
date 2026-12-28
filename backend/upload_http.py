"""
backend.upload_http —— 拖拽上传的本机回环二进制通道
====================================================
背景（用户实报「文件拖动上传还是会比较慢」）：
  浏览器 `<input type=file>` / 拖放只给 File 对象、拿不到本地绝对路径，旧实现只能
  把文件读成 base64 经 pywebview 的 js_api（JSON-RPC）桥送进 Python。实测 140MB
  的 APK 过桥耗时 54.5 秒（~3.5MB/s），且 base64 比原始字节膨胀 1/3；把分片从
  4MB 压到 1MB 只解决了「批量拖入卡死」，并没有减少过桥的字节总量 —— 拖一个大
  文件依旧要等几十秒，纯编解码与 JSON 序列化就在那里。

本模块照搬 backend.mirror_service.FrameServer 的已验证模式：在 **127.0.0.1 随机
端口**起一个 ThreadingHTTPServer，前端用 `fetch(url, {method:"POST", body: Blob})`
  把二进制分片直送后端，完全绕开 base64 与 JS 桥；后端把分片追加进 %TEMP% 的
  中转文件，最后一片到齐后仍由 FileMixin 的既有链路执行 adb push、推进度事件、
  处理取消与目录刷新（与 file_upload_chunk 共用 _accept_upload_part）。

安全边界：
  * 只绑 127.0.0.1，且拒绝非回环客户端；
  * 每次启动生成随机 token，请求须经 constant-time 比较；
  * 单请求体积设上限，路径只认 /upload；
  * 前端若被 WebView2 策略拦下或服务未就绪，自动回退到既有 base64 分片通道。
"""
import contextlib
import hmac
import json
import secrets
import threading
from urllib.parse import parse_qs, urlsplit

MAX_PART_BYTES = 8 * 1024 * 1024


class UploadHTTPServer:
    """本机回环二进制分片接收服务（与 FrameServer 同构，惰性启动、幂等关闭）。"""

    def __init__(self, handle_part):
        self._handle_part = handle_part
        self._token = secrets.token_hex(16)
        self._lock = threading.Lock()
        self._httpd = None
        self._port = 0
        self._thread = None

    @property
    def token(self):
        return self._token

    @property
    def port(self):
        return self._port

    def start(self):
        """启动服务并返回 URL；重复调用幂等，异常一律降级为空串。"""
        with self._lock:
            if self._httpd is not None:
                return self.url()
            try:
                from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

                api = self

                class _Server(ThreadingHTTPServer):
                    allow_reuse_address = True
                    daemon_threads = True

                class _Handler(BaseHTTPRequestHandler):
                    server_version = "ADCUpload/1.0"

                    def log_message(self, fmt, *args):
                        # 别把包含 query token 的请求行写进 stderr / 运行日志。
                        return None

                    def _cors(self):
                        origin = self.headers.get("Origin", "")
                        # WebView2 加载本地 HTML 时 origin 通常是 "null" 或 file://；
                        # 允许本机页面与回环来源，其余一律不给跨域许可。
                        if origin == "null" or origin.startswith(("file://",
                                                                  "http://127.0.0.1",
                                                                  "http://localhost")):
                            self.send_header("Access-Control-Allow-Origin", origin or "*")
                            self.send_header("Vary", "Origin")
                        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
                        self.send_header("Access-Control-Allow-Headers",
                                         "Content-Type, X-ADC-Task, X-ADC-Index, "
                                         "X-ADC-Total, X-ADC-Serial, X-ADC-Name, "
                                         "X-ADC-Remote")

                    def _reply(self, code, payload):
                        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                        self.send_response(code)
                        self._cors()
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header("Content-Length", str(len(raw)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        with contextlib.suppress(Exception):
                            self.wfile.write(raw)

                    def _local_only(self):
                        addr = str(self.client_address[0] or "")
                        return addr.startswith("127.") or addr == "::1"

                    def do_OPTIONS(self):
                        if not self._local_only():
                            self.send_error(403, "local only")
                            return
                        self.send_response(204)
                        self._cors()
                        self.send_header("Content-Length", "0")
                        self.end_headers()

                    def do_POST(self):
                        if not self._local_only():
                            self.send_error(403, "local only")
                            return
                        u = urlsplit(self.path)
                        try:
                            length = int(self.headers.get("Content-Length") or "0")
                        except (TypeError, ValueError):
                            self._reply(400, {"ok": False, "reason": "bad_length"})
                            return
                        # 先消费请求体（只到安全上限）再拒绝：否则 403/404/413 直接关
                        # 连接会让浏览器 fetch 只看到 Broken pipe / 网络错误，拿不到
                        # 明确的 JSON 原因，误把「服务端主动拒收」当成通道不可用。
                        data = b""
                        if 0 < length <= MAX_PART_BYTES * 2:
                            with contextlib.suppress(Exception):
                                data = self.rfile.read(length)
                        if u.path != "/upload":
                            self._reply(404, {"ok": False, "reason": "not_found"})
                            return
                        tok = (parse_qs(u.query).get("token") or [""])[0]
                        if not hmac.compare_digest(tok, api.token):
                            self._reply(403, {"ok": False, "reason": "bad_token"})
                            return
                        if length <= 0 or length > MAX_PART_BYTES:
                            self._reply(413, {"ok": False, "reason": "part_too_large"})
                            return
                        if len(data) != length:
                            self._reply(400, {"ok": False, "reason": "short_read"})
                            return
                        try:
                            res = api._handle_part(
                                self.headers.get("X-ADC-Serial") or "",
                                self.headers.get("X-ADC-Name") or "",
                                self.headers.get("X-ADC-Remote") or "",
                                self.headers.get("X-ADC-Task") or "",
                                self.headers.get("X-ADC-Index") or "",
                                self.headers.get("X-ADC-Total") or "",
                                data)
                        except Exception as e:  # noqa: BLE001  绝不把异常冒泡到 HTTP 线程
                            res = {"ok": False, "reason": f"上传分片失败：{e}"}
                        self._reply(200 if res and res.get("ok") else 400,
                                    res or {"ok": False, "reason": "upload_failed"})

                self._httpd = _Server(("127.0.0.1", 0), _Handler)
                self._port = self._httpd.server_address[1]
                self._thread = threading.Thread(
                    target=self._httpd.serve_forever, daemon=True,
                    name="adc-upload-http")
                self._thread.start()
                return self.url()
            except Exception:  # noqa: BLE001  环境缺 http.server / 绑定失败 → 前端回退
                with contextlib.suppress(Exception):
                    if self._httpd is not None:
                        self._httpd.server_close()
                self._httpd = None
                self._port = 0
                return ""

    def url(self):
        return f"http://127.0.0.1:{self._port:d}" if self._port else ""

    def endpoint(self):
        """给前端 file_upload_endpoint() 的载荷；token 只随 API 返回一次。"""
        return {"url": self.url(), "token": self._token if self._port else ""}

    def stop(self):
        httpd, self._httpd, self._port = self._httpd, None, 0
        if httpd is None:
            return
        with contextlib.suppress(Exception):
            httpd.shutdown()
        with contextlib.suppress(Exception):
            httpd.server_close()
