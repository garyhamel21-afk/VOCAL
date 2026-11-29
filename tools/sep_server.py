# -*- coding: utf-8 -*-
"""VOCAL AI 보컬 분리 도우미.

노래방 화면(index.html)이 음원을 보내면 Demucs로 보컬을 떼어 내고 반주만 돌려준다.
- 이 PC 안(127.0.0.1)에서만 응답한다.
- 브라우저 요청은 내 PC에서 연 페이지(file:// 또는 localhost)에서 온 것만 받는다.
- 쓸 때만 켜 두고, 다 쓰면 창을 닫는다.

실행: AI분리_시작.bat  (= .sep\\venv\\Scripts\\python.exe -X utf8 tools\\sep_server.py)
"""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
SEP = ROOT / ".sep"
TMP = SEP / "tmp"
# 모델 파일을 프로젝트 폴더 안에 둔다 (사용자 홈 폴더를 건드리지 않는다)
os.environ.setdefault("HF_HOME", str(SEP / "models" / "hf"))
os.environ.setdefault("TORCH_HOME", str(SEP / "models" / "torch"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

HOST, PORT = "127.0.0.1", 8770
MODEL_NAME = os.environ.get("VOCAL_SEP_MODEL", "htdemucs")
SR = 44100
MAX_BODY = 400 * 1024 * 1024          # 음원 하나의 최대 크기
MAX_SECONDS = 20 * 60                 # 20분보다 긴 음원은 받지 않는다
ALLOWED_ORIGIN = re.compile(r"^(null|https?://(localhost|127\.0\.0\.1)(:\d+)?)$")

jobs = {}                             # id → {state, progress, error, out, t0}
jobs_lock = threading.Lock()
work = queue.Queue()
model = None
FFMPEG = shutil.which("ffmpeg")


def log(msg):
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)


def load_model():
    global model
    import torch
    from demucs.pretrained import get_model
    cached = any((SEP / "models" / "hf").glob("hub/models--*/snapshots/*/*.safetensors"))
    if cached:
        # 이미 내려받은 모델이 있으면 인터넷 없이 바로 쓴다
        os.environ["HF_HUB_OFFLINE"] = "1"
        log(f"AI 모델({MODEL_NAME})을 불러오는 중…")
    else:
        log(f"AI 모델({MODEL_NAME})을 내려받는 중… 처음 한 번만 하며 인터넷이 필요합니다 (약 80MB)")
    try:
        m = get_model(MODEL_NAME)
    except Exception:
        if not cached:
            raise
        os.environ.pop("HF_HUB_OFFLINE", None)      # 저장된 모델이 깨졌으면 다시 내려받는다
        log("저장된 모델을 읽지 못해 다시 내려받습니다…")
        m = get_model(MODEL_NAME)
    m.eval()
    model = m
    log(f"모델 준비됨 · 분리 대상: {', '.join(m.sources)} · CPU 스레드 {torch.get_num_threads()}개")


def decode(path):
    """어떤 형식이든 ffmpeg로 44.1kHz 스테레오 실수 샘플로 바꾼다."""
    import torch
    p = subprocess.run(
        [FFMPEG, "-v", "error", "-nostdin", "-i", str(path), "-vn", "-sn", "-dn",
         "-t", str(MAX_SECONDS), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
        capture_output=True)
    if p.returncode != 0 or len(p.stdout) < SR * 8:
        raise RuntimeError("음원을 읽을 수 없습니다 (지원하지 않는 형식이거나 너무 짧습니다)")
    raw = bytearray(p.stdout[: len(p.stdout) // 8 * 8])
    return torch.frombuffer(raw, dtype=torch.float32).view(-1, 2).t().contiguous()   # (2, T)


def encode_flac(wav, path):
    """(2, T) 샘플을 16비트 FLAC으로 저장한다 (곡마다 브라우저에 저장되므로 용량을 아낀다)."""
    data = wav.clamp(-1, 1).t().contiguous().numpy().tobytes()
    p = subprocess.run(
        [FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
         "-c:a", "flac", "-sample_fmt", "s16", str(path)],
        input=data, capture_output=True)
    if p.returncode != 0:
        raise RuntimeError("결과를 저장하지 못했습니다: " + p.stderr.decode("utf-8", "replace")[-200:].strip())


def separate(job_id, src):
    import torch
    from demucs.apply import apply_model
    job = jobs[job_id]
    wav = decode(src)
    total = wav.shape[1]
    log(f"분리 시작 · 길이 {total / SR / 60:.1f}분")
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    last = [0.0]

    def cb(d):
        if d.get("state") != "end":
            return
        n_models = max(1, d.get("models", 1))
        done = (d.get("model_idx_in_bag", 0) + min(1.0, (d.get("segment_offset", 0) + SR * 7) / total)) / n_models
        job["progress"] = max(job["progress"], min(0.97, 0.02 + 0.95 * done))
        if time.time() - last[0] > 5:
            last[0] = time.time()
            log(f"  {job['progress'] * 100:3.0f}%")

    job["progress"] = 0.02
    with torch.no_grad():
        out = apply_model(model, ((wav - mean) / std)[None], shifts=1, split=True, overlap=0.25,
                          progress=False, device="cpu", callback=cb, callback_arg={})[0]
    out = out * std + mean
    names = list(model.sources)
    vi = names.index("vocals")
    inst = sum(out[i] for i in range(len(names)) if i != vi)       # 보컬을 뺀 나머지(드럼+베이스+기타 등)
    dst = TMP / f"{job_id}.flac"
    encode_flac(inst, dst)
    job["out"] = dst
    job["progress"] = 1.0
    log(f"분리 완료 · {time.time() - job['t0']:.0f}초 걸림")


def worker():
    while True:
        job_id, src = work.get()
        job = jobs[job_id]
        job["state"] = "running"
        try:
            separate(job_id, src)
            job["state"] = "done"
        except Exception as e:                       # noqa: BLE001 — 실패 이유를 화면에 그대로 알려 준다
            job["state"] = "error"
            job["error"] = str(e)
            log("분리 실패: " + str(e))
        finally:
            try:
                Path(src).unlink()
            except OSError:
                pass


def cleanup_old():
    """30분 지난 결과 파일은 지운다."""
    now = time.time()
    with jobs_lock:
        for jid in [j for j, v in jobs.items() if now - v["t0"] > 1800 and v["state"] in ("done", "error")]:
            out = jobs[jid].get("out")
            if out:
                try:
                    Path(out).unlink()
                except OSError:
                    pass
            del jobs[jid]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "VocalSep/1"

    def log_message(self, *a):                       # 기본 접속 기록은 끈다
        pass

    def origin_ok(self):
        o = self.headers.get("Origin")
        return o is None or bool(ALLOWED_ORIGIN.match(o))

    def cors(self):
        o = self.headers.get("Origin")
        if o and ALLOWED_ORIGIN.match(o):
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "content-type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_text(self, code, text):
        body = text.encode("utf-8")
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204 if self.origin_ok() else 403)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if not self.origin_ok():
            return self.send_text(403, "허용되지 않은 출처입니다")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/ping":
            busy = any(v["state"] in ("queued", "running") for v in jobs.values())
            return self.send_json(200, {"ok": True, "app": "vocal-sep", "model": MODEL_NAME, "busy": busy})
        jid = (q.get("id") or [""])[0]
        job = jobs.get(jid)
        if u.path == "/status":
            if not job:
                return self.send_json(404, {"state": "error", "error": "작업을 찾을 수 없습니다 (도우미를 다시 켰나요?)"})
            return self.send_json(200, {"state": job["state"], "progress": job["progress"], "error": job["error"],
                                        "seconds": round(time.time() - job["t0"])})
        if u.path == "/result":
            if not job or job["state"] != "done" or not job.get("out"):
                return self.send_text(404, "결과가 없습니다")
            data = Path(job["out"]).read_bytes()
            self.send_response(200)
            self.cors()
            self.send_header("Content-Type", "audio/flac")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return None
        return self.send_text(404, "없는 주소입니다")

    def do_POST(self):
        if not self.origin_ok():
            return self.send_text(403, "허용되지 않은 출처입니다")
        if urlparse(self.path).path != "/separate":
            return self.send_text(404, "없는 주소입니다")
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > MAX_BODY:
            self.close_connection = True
            return self.send_text(413, "음원이 없거나 너무 큽니다 (최대 400MB)")
        cleanup_old()
        if sum(1 for v in jobs.values() if v["state"] in ("queued", "running")) >= 2:
            self.close_connection = True
            return self.send_text(429, "이미 분리 중인 곡이 있습니다. 끝난 뒤 다시 시도하세요")
        jid = uuid.uuid4().hex
        src = TMP / f"{jid}.in"
        left = n
        with open(src, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            src.unlink(missing_ok=True)
            return self.send_text(400, "음원을 끝까지 받지 못했습니다")
        with jobs_lock:
            jobs[jid] = {"state": "queued", "progress": 0.0, "error": None, "out": None, "t0": time.time()}
        work.put((jid, src))
        log(f"음원 받음 · {n / 1e6:.1f}MB")
        return self.send_json(200, {"id": jid})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # 브라우저가 탭을 닫아 연결이 끊긴 것은 오류가 아니므로 화면을 어지럽히지 않는다
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def main():
    print("=" * 62)
    print(" VOCAL AI 보컬 분리 도우미")
    print("=" * 62, flush=True)
    if not FFMPEG:
        log("ffmpeg를 찾을 수 없습니다. 터미널에서 'winget install Gyan.FFmpeg' 로 설치한 뒤 다시 실행하세요.")
        return 1
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True, exist_ok=True)
    try:
        srv = Server((HOST, PORT), Handler)
    except OSError:
        log(f"{PORT}번 포트를 쓸 수 없습니다. 도우미가 이미 켜져 있는지 확인하세요.")
        return 1
    load_model()
    threading.Thread(target=worker, daemon=True).start()
    print()
    log("준비 완료 — 이 창을 켜 둔 채 노래방 화면에서 [✨ AI 분리]를 누르세요.")
    log("다 쓰면 이 창을 닫으면 됩니다.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
