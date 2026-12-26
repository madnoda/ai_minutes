#!/usr/bin/env python3
#
# Copyright 2026 Atsushi Noda
#
# SPDX-License-Identifier: Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
"""AI Minutes v0.4 — offline meeting minutes, Windows / Ubuntu.

Install: python -m pip install sounddevice
Run:     python ai_minutes.py
"""
import argparse
import datetime as dt
import os
from pathlib import Path
import queue
import json
import math
import re
import secrets
import socket
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from tkinter import messagebox
import wave

VERSION = "0.4"
BG = "#f7f8fa"
FG = "#222831"
MUTED = "#57616e"
COLORS = {
    "idle": "#e1e5eb",
    "starting": "#bcc4cf",
    "recording": "#c92d39",
    "stopping": "#e3a141",
    "transcribing": "#e3a141",
    "generating": "#2563eb",
    "done": "#21854d",
    "error": "#e1e5eb",
}


def open_unique_recording(directory):
    """Create exclusively, so an existing meeting is never overwritten."""
    directory.mkdir(parents=True, exist_ok=True)
    stem = dt.datetime.now().strftime("audio_%Y%m%d%H%M%S")
    for index in range(1000):
        suffix = "" if index == 0 else f"_{index:03d}"
        path = directory / f"{stem}{suffix}.wav"
        try:
            return path, path.open("xb")
        except FileExistsError:
            continue
    raise RuntimeError("録音ファイル名を確保できませんでした。")


class RecordingStop(threading.Event):
    """Record the actual stop request, not the delayed worker exit."""
    def __init__(self):
        super().__init__()
        self.requested_at = None

    def set(self):
        if self.requested_at is None:
            self.requested_at = time.monotonic()
        super().set()


def recording_stats(path, elapsed, overflows, tolerance):
    # Read the finished WAV header rather than trusting the worker's counter.
    with wave.open(str(path), "rb") as wav:
        seconds = wav.getnframes() / wav.getframerate()
    missing = max(0.0, elapsed - seconds)
    ratio = 100 * seconds / elapsed if elapsed > 0 else None
    return {
        "elapsed": elapsed, "seconds": seconds, "missing": missing,
        "ratio": ratio, "overflows": overflows,
        "warning": overflows > 0 or abs(elapsed - seconds) > tolerance,
    }


def recording_summary(stats):
    ratio = stats["ratio"]
    ratio_text = f"{ratio:.2f}%" if ratio is not None else "—"
    return (f"録音経過：{format_duration(stats['elapsed'])} / "
            f"WAV：{format_duration(stats['seconds'])}\n"
            f"不足（推定）：{stats['missing']:.2f} 秒 / 収録率：{ratio_text}\n"
            f"入力オーバーフロー：{stats['overflows']} 回")


def record_audio(args, stop, messages):
    """Worker: stream PCM to disk and track capture integrity."""
    path = None
    log = None
    frames = 0
    overflows = 0
    rate = args.sample_rate
    started = None

    def log_line(message):
        print(message, flush=True)
        if log is not None:
            try:
                log.write(dt.datetime.now().isoformat(timespec="seconds") +
                          " " + message + "\n")
                log.flush()
            except OSError as exc:
                print(f"録音ログ書き込みエラー: {exc}", flush=True)

    try:
        import sounddevice as sd
        sd.check_input_settings(device=args.device, channels=1,
                                dtype="int16", samplerate=rate)
        # Prepare the file before starting the audio stream.
        path, raw = open_unique_recording(args.output_dir)
        with raw, wave.open(raw, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            wav.writeframes(b"")
            raw.flush()
            log_path = path.with_suffix(".recording.log")
            try:
                log = log_path.open("x", encoding="utf-8")
            except OSError as exc:
                print(f"録音ログ作成エラー: {exc}", flush=True)
            with sd.RawInputStream(device=args.device, samplerate=rate,
                                   channels=1, dtype="int16",
                                   blocksize=1024) as stream:
                started = time.monotonic()
                log_line(f"Recording: {path.name} / {rate} Hz / mono / int16 "
                         f"/ device={stream.device}")
                messages.put(("started", (path, started)))
                next_flush = started + 1
                next_log = started + 10
                # Keep disk I/O off the GUI thread, as in v0.3.
                while not stop.is_set():
                    data, overflow = stream.read(1024)
                    now = time.monotonic()
                    if overflow:
                        overflows += 1
                        log_line(f"INPUT_OVERFLOW t={now-started:.3f}s "
                                 f"captured={frames/rate:.3f}s count={overflows}")
                    wav.writeframes(data)
                    frames += len(data) // 2
                    if now >= next_flush:
                        raw.flush()
                        messages.put(("recording_progress", (now-started, frames/rate, overflows)))
                        next_flush = now + 1
                    if now >= next_log:
                        log_line(f"PROGRESS elapsed={now-started:.3f}s "
                                 f"captured={frames/rate:.3f}s "
                                 f"overflows={overflows}")
                        next_log = now + 10
                finished = time.monotonic()
                requested = getattr(stop, "requested_at", None)
                elapsed = max(0.0, (requested if requested is not None else finished) - started)
        if not frames:
            if path is not None:
                path.unlink(missing_ok=True)
            raise RuntimeError("音声データがありません。もう一度録音してください。")
        stats = recording_stats(path, elapsed, overflows, args.recording_tolerance)
        log_line(f"Saved: {path.resolve()} elapsed={stats['elapsed']:.3f}s "
                 f"wav={stats['seconds']:.3f}s estimated_missing={stats['missing']:.3f}s "
                 f"ratio={stats['ratio']} overflows={overflows} "
                 f"warning={stats['warning']}")
        messages.put(("done", (path, stats)))
    except Exception as exc:
        log_line(f"RECORDING_ERROR: {exc} frames={frames} overflows={overflows}")
        saved = None
        if path is not None:
            if frames:
                saved = path
            else:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    saved = path
        messages.put(("error", (str(exc), saved)))
    finally:
        if log is not None:
            try:
                log.close()
            except OSError:
                pass


def transcribe_audio(args, audio_path, cancel, messages):
    """Run whisper.cpp in a worker and publish only a successful transcript."""
    started = time.monotonic()
    audio_path = audio_path.resolve()
    target = audio_path.with_suffix(".txt")
    process = None
    try:
        if target.exists():
            raise RuntimeError(f"既存の文字起こしを上書きしません：{target}")
        if not audio_path.is_file():
            raise FileNotFoundError(audio_path)
        # A temporary file distinguishes this run's result from stale output.
        with tempfile.TemporaryDirectory(prefix="whisper_", dir=audio_path.parent) as td:
            prefix = Path(td) / "result"
            command = [
                str(args.whisper_exe), "-m", str(args.whisper_model),
                "-f", str(audio_path), "-l", args.language,
                "-t", str(args.whisper_threads), "-otxt", "-of", str(prefix),
                "-pp",
            ]
            if args.whisper_device == "cpu":
                command.append("-ng")
            if args.whisper_prompt:
                command.extend(["--prompt", args.whisper_prompt])
            if cancel.is_set():
                messages.put(("transcript_cancelled", audio_path))
                return
            print(f"Whisper: {args.whisper_model.name} / {args.whisper_device}",
                  flush=True)
            # Inherit console output: progress and errors remain visible.
            process = subprocess.Popen(command, cwd=str(args.whisper_exe.parent))
            while process.poll() is None:
                if cancel.wait(0.2):
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                    messages.put(("transcript_cancelled", audio_path))
                    return
            if cancel.is_set():
                messages.put(("transcript_cancelled", audio_path))
                return
            if process.returncode != 0:
                raise RuntimeError(f"whisper-cli 終了コード: {process.returncode}")
            result = prefix.with_suffix(".txt")
            if not result.is_file():
                raise RuntimeError("Whisperの出力ファイルがありません。")
            data = result.read_bytes()
            if not data.decode("utf-8-sig").strip():
                raise RuntimeError("文字起こし結果が空です。音声を確認してください。")
            # Exclusive creation protects an existing transcript.
            with target.open("xb") as out:
                out.write(data)
        elapsed = time.monotonic() - started
        print(f"Saved: {target} / Whisper elapsed: {elapsed:.3f} s", flush=True)
        messages.put(("transcript_done", (target, elapsed)))
    except Exception as exc:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        messages.put(("transcript_error", (str(exc), audio_path)))


# The established technical-meeting prompt from local_llm_minutes.py.
MINUTES_PROMPT = """あなたは高度な技術知識を有する
研究開発プロジェクトの議事録作成担当者です。

以下のWhisper文字起こしから、
正式な技術会議議事録を日本語のMarkdownで作成してください。

これは会議の概要や簡潔な要約を作成する作業ではありません。
後日、研究者が技術的な議論や実験条件を
確認するために使用する詳細な議事録です。

【重要な作成方針】

1. 発表者または研究機関ごとに章を分ける。

2. 各発表について、以下を可能な限り記録する。
   ・研究目的
   ・研究方法
   ・実験条件
   ・シミュレーション条件
   ・定量的な結果
   ・技術的課題
   ・今後の予定

3. 発言中の重要な数値を省略しない。
   周波数、距離、角度、誤差、精度、処理時間、
   利得、SNR、CNR、CINR、EVM、衛星数、
   試行回数、改善率などを保存する。

4. 質疑応答を重視する。
   特に以下を省略しない。
   ・発表内容に対する技術的な指摘
   ・評価条件や設計基準への疑問
   ・異なる方式の比較
   ・問題点に対する代替案
   ・発表者の回答
   ・未解決の技術的問題

5. 実測結果、シミュレーション結果、
   理想条件での計算結果、今後の目標を区別する。

6. 正式な決定事項、提案、検討事項、
   未確定事項を明確に区別する。

7. Whisperによる誤変換は技術的文脈から
   合理的に修正する。
   ただし、不明な人物名や数値は創作せず、
   要確認と記載する。

8. 会議の前半だけでなく、
   最後の発表者まで均等に内容を抽出する。

9. 単に議事録を短くすることを目的としない。
   重要な技術情報を可能な限り保存する。

10. 発言にない決定事項、数値、人物名、
    担当者、期限は創作しない。

【出力構成】

# 会議名
## 会議概要
## 会議の目的
## 全体スケジュール
## 各機関からの報告
### 研究目的
### 研究方法・実験条件
### 定量的な結果
### 質疑応答
### 今後の課題
## 確認事項・合意事項
## 未解決事項
## 次のアクション

数値や実験条件は、必要に応じて表形式で整理する。

余計な前置きは書かず、議事録本文のみを返すこと。
【技術的な正確性に関する追加指示】

・数値だけでなく、その数値が得られた評価条件を
  必ずセットで記録すること。

・異なる実験条件やシミュレーション条件の
  数値を混同しないこと。

・アップリンクとダウンリンク、
  IF1とIF2など、異なる系統の結果を
  一つにまとめないこと。

・実機実験による実証と、
  シミュレーションによる確認を明確に区別すること。

・研究発表者の説明だけでなく、
  質問者による技術的な指摘と発表者の回答を
  可能な限り記録すること。

・略語の正式名称や人名が不明な場合は
  推測で補完せず、要確認と記載すること。

・論文投稿期限、実験予定、報告期限など、
  日付を伴う発言を省略しないこと。

・議事録を終了する前に、全研究機関について
  研究成果、数値、質疑応答、未解決事項、
  今後の予定の記載漏れがないか確認すること。
"""
MINUTES_SYSTEM = "あなたは技術的な内容を正確に整理する日本語の議事録作成者です。"


class Cancelled(Exception):
    pass


def build_minutes_prompt(args, transcript):
    prompt = (args.prompt_file.read_text(encoding="utf-8-sig")
              if args.prompt_file else MINUTES_PROMPT)
    extra = [args.additional_prompt]
    if args.additional_prompt_file:
        extra.append(args.additional_prompt_file.read_text(encoding="utf-8-sig"))
    extra = "\n".join(x.strip() for x in extra if x.strip())
    if extra:
        prompt += ("\n\n【会議の補足情報】\n" + extra +
                   "\n人名や専門用語の明らかな誤認識は補足情報に基づき修正する。"
                   "補足情報のみから発言者や発言内容、決定事項を推測しない。")
    return prompt.rstrip() + "\n\n--- 文字起こし ---\n" + transcript


def stop_process(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def minutes_target(transcript):
    stem = transcript.stem
    if stem.startswith("audio_"):
        stem = stem[len("audio_"):]
    return transcript.with_name("minutes_" + stem + ".md")


def write_new_text(path, content):
    # Never overwrite a finished or partial minutes file.
    with path.open("x", encoding="utf-8", newline="\n") as fp:
        fp.write(content)


def generate_minutes(args, transcript_path, audio_path, cancel, messages):
    """Manage our own local server, then release its memory before completion."""
    process = None
    started = time.monotonic()
    result = None
    transcript_path = transcript_path.resolve()
    target = minutes_target(transcript_path)
    opener = build_opener(ProxyHandler({}))  # never send meeting text via a proxy
    base = f"http://127.0.0.1:{args.port}"
    key = secrets.token_urlsafe(24)

    def check_cancel():
        if cancel.is_set():
            raise Cancelled()

    def request_json(path, payload=None, timeout=5):
        req = Request(base + path, headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        }, data=None if payload is None else
            json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        try:
            with opener.open(req, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as exc:
            detail = exc.read(65536).decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc

    try:
        check_cancel()
        if target.exists():
            raise FileExistsError(f"既存の議事録を上書きしません：{target}")
        source = transcript_path.read_text(encoding="utf-8-sig")
        source = re.sub(r"(?m)^\s*\[\d{2}:\d{2}(?::\d{2})?\.\d{3}\s*-->\s*\d{2}:\d{2}(?::\d{2})?\.\d{3}\]\s*", "", source)
        if not source.strip():
            raise ValueError("文字起こしファイルが空です。")
        prompt = build_minutes_prompt(args, source)
        # Refuse to adopt or stop a server launched by the user.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", args.port))
            except OSError as exc:
                raise RuntimeError(f"ポート {args.port} は使用中です。"
                                   "既存のサーバーを終了するか --port で変更してください。") from exc
        cmd = [
            str(args.llama_exe), "-m", str(args.llm_model),
            "-ngl", str(args.ngl), "--threads", str(args.llm_threads),
            "--ctx-size", str(args.ctx_size), "--parallel", "1",
            "--batch-size", str(args.batch_size), "--ubatch-size", str(args.ubatch_size),
            "--cache-ram", "0", "--host", "127.0.0.1",
            "--port", str(args.port), "--timeout", str(args.timeout),
            "--no-context-shift", "--api-key", key,
        ]
        if args.split_mode:
            cmd += ["--split-mode", args.split_mode]
        if args.tensor_split:
            cmd += ["--tensor-split", args.tensor_split]
        print(f"Starting llama-server: {args.llm_model.name} / ngl={args.ngl}", flush=True)
        check_cancel()
        process = subprocess.Popen(cmd, cwd=str(args.llama_exe.parent))
        deadline = time.monotonic() + args.startup_timeout
        while True:
            check_cancel()
            if process.poll() is not None:
                raise RuntimeError(f"llama-server 終了コード: {process.returncode}")
            try:
                if request_json("/health", timeout=2).get("status") == "ok":
                    break
            except (OSError, RuntimeError, ValueError):
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError("llama-serverの起動待ちがタイムアウトしました。")
            cancel.wait(0.5)
        check_cancel()
        models = request_json("/v1/models", timeout=15)["data"]
        if len(models) != 1:
            raise RuntimeError("llama-serverにモデルが1個だけ必要です。")
        payload = {
            "model": models[0]["id"],
            "messages": [{"role": "system", "content": MINUTES_SYSTEM},
                         {"role": "user", "content": prompt}],
            "temperature": 0.0, "seed": 12345,
            "max_tokens": args.max_tokens, "stream": False, "cache_prompt": False,
        }
        messages.put(("llm_ready", None))
        t0 = time.monotonic()
        replies = queue.Queue()

        def call_api():
            try:
                replies.put((True, request_json("/v1/chat/completions", payload, args.timeout)))
            except Exception as exc:
                replies.put((False, exc))

        # A separate HTTP thread makes closing the window responsive even
        # during a non-streaming request. Only our server is terminated.
        threading.Thread(target=call_api, daemon=True).start()
        deadline = t0 + args.timeout
        while True:
            check_cancel()
            try:
                ok, response = replies.get(timeout=0.2)
                break
            except queue.Empty:
                if process.poll() is not None:
                    raise RuntimeError(f"llama-server 終了コード: {process.returncode}")
                if time.monotonic() >= deadline:
                    raise TimeoutError("議事録生成タイムアウト。--timeout を増やしてください。")
        if not ok:
            raise response
        check_cancel()
        elapsed = time.monotonic() - t0
        choice = response["choices"][0]
        output = choice.get("message", {}).get("content") or ""
        if not isinstance(output, str) or not output.strip():
            raise ValueError("LLMから議事録本文が返りませんでした。")
        usage = response.get("usage") or {}
        n_in = usage.get("prompt_tokens", "unknown")
        n_out = usage.get("completion_tokens", "unknown")
        print(f"Elapsed time:  {elapsed:.3f} s\nInput tokens:  {n_in}\nOutput tokens: {n_out}", flush=True)
        if choice.get("finish_reason") != "stop":
            partial = target.with_suffix(".partial.md")
            write_new_text(partial, output)
            raise RuntimeError(f"生成が正常終了していません（{choice.get('finish_reason')}）。"
                               f"途中結果：{partial.name}。元ファイルは残します。")
        write_new_text(target, output)
        # Deletion happens only after a successful, complete API response
        # AND a saved Markdown file. Never infer an audio path from a TXT.
        warnings = []
        if not cancel.is_set():
            for enabled, path in ((args.delete_audio, audio_path),
                                  (args.delete_transcript, transcript_path)):
                if enabled and path is not None:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError as exc:
                        warnings.append(f"{path.name}: {exc}")
        print(f"Saved: {target} / total including startup: {time.monotonic()-started:.3f} s", flush=True)
        result = ("minutes_done", (target, elapsed, n_in, n_out, warnings))
    except Cancelled:
        result = ("minutes_cancelled", transcript_path)
    except Exception as exc:
        result = ("minutes_error", (str(exc), transcript_path))
    finally:
        try:
            stop_process(process)
        except Exception as exc:
            print(f"llama-server終了エラー: {exc}", flush=True)
        if result is not None:
            messages.put(result)


def format_duration(seconds):
    minutes, sec = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{sec:02d}"


class RecorderApp:
    def __init__(self, root, args):
        self.root = root
        self.args = args
        self.state = "idle"
        self.started_at = None
        self.path = None
        self.stop = threading.Event()
        self.messages = queue.Queue()
        self.worker = None
        self.recording_seconds = None
        self.overflows = 0
        self.recording_result = None
        self.closing = False

        root.title(f"AI Minutes v{VERSION}")
        root.geometry("440x470")
        root.minsize(380, 430)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.canvas = tk.Canvas(root, width=160, height=160, bg=BG,
                                highlightthickness=0, takefocus=True,
                                cursor="hand2")
        self.canvas.pack(pady=(25, 6))
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Return>", self.click)
        self.canvas.bind("<space>", self.click)
        self.canvas.bind("<FocusIn>", lambda e: self.draw())
        self.canvas.bind("<FocusOut>", lambda e: self.draw())

        self.timer = tk.StringVar(value="00:00:00")
        tk.Label(root, textvariable=self.timer, font=("TkFixedFont", 25),
                 bg=BG, fg=FG).pack()
        self.status = tk.StringVar(value="マイクボタンを押して録音開始")
        tk.Label(root, textvariable=self.status, bg=BG, fg=FG,
                 font=("TkDefaultFont", 11), wraplength=320).pack(pady=(8, 4))
        self.detail = tk.StringVar(value="")
        tk.Label(root, textvariable=self.detail, bg=BG, fg=MUTED,
                 font=("TkDefaultFont", 9), justify="center",
                 wraplength=320).pack(padx=12)

        self.integrity = tk.StringVar(value="")
        self.integrity_label = tk.Label(root, textvariable=self.integrity,
            bg=BG, fg=MUTED, font=("TkDefaultFont", 9), justify="center",
            wraplength=390)
        self.integrity_label.pack(padx=10, pady=(5, 0))

        footer = tk.Frame(root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=20, pady=14)
        tk.Label(footer, text=f"v{VERSION}", bg=BG, fg=MUTED).pack(side="left")
        tk.Label(footer, text="@madnoda", bg=BG, fg=MUTED).pack(side="right")
        # Tk 8.6 supports PNG directly; no Pillow or QR generator needed.
        self.qr_photo = None
        qr_path = (args.qr_image.expanduser() if args.qr_image is not None
                   else Path(__file__).resolve().parent / "qr.png")
        if qr_path.is_file():
            try:
                photo = tk.PhotoImage(master=root, file=str(qr_path))
                # Preserve aspect ratio and use integer scaling.
                factor = max(1, (max(photo.width(), photo.height()) + 179) // 180)
                self.qr_photo = photo.subsample(factor, factor) if factor > 1 else photo
                tk.Label(footer, image=self.qr_photo, bg=BG, borderwidth=0).pack(side="left", padx=12)
                root.geometry("440x650")
                root.minsize(380, 600)
            except tk.TclError as exc:
                print(f"QR画像を表示できません: {qr_path}: {exc}", flush=True)
        elif args.qr_image is not None:
            print(f"QR画像が見つかりません: {qr_path}", flush=True)

        self.draw()
        root.after(80, self.poll)
        if args.audio_file is not None:
            root.after_idle(lambda: self.start_transcription(args.audio_file))
        elif args.transcript_file is not None:
            root.after_idle(lambda: self.start_minutes(args.transcript_file, None))

    def draw(self):
        c = self.canvas
        c.delete("all")
        color = COLORS[self.state]
        ink = "#ffffff" if self.state in ("recording", "done", "generating") else FG
        outline = "#657181" if self.root.focus_get() == c else color
        c.create_oval(10, 10, 150, 150, fill=color, outline=outline, width=2)
        # Rounded microphone capsule, U-shaped cradle, stand and foot.
        c.create_line(65, 58, 65, 77, fill=ink, width=5, capstyle="round")
        c.create_line(95, 58, 95, 77, fill=ink, width=5, capstyle="round")
        c.create_arc(65, 43, 95, 73, start=0, extent=180,
                     style="arc", outline=ink, width=5)
        c.create_arc(65, 62, 95, 92, start=180, extent=180,
                     style="arc", outline=ink, width=5)
        c.create_arc(51, 53, 109, 107, start=180, extent=180,
                     style="arc", outline=ink, width=5)
        c.create_line(51, 78, 51, 80, fill=ink, width=5, capstyle="round")
        c.create_line(109, 78, 109, 80, fill=ink, width=5, capstyle="round")
        c.create_line(80, 107, 80, 122, fill=ink, width=5, capstyle="round")
        c.create_line(63, 122, 97, 122, fill=ink, width=5, capstyle="round")

    def click(self, event=None):
        if self.closing:
            return "break"
        if self.state in ("idle", "done", "error"):
            self.start()
        elif self.state == "recording":
            self.request_stop()
        return "break"

    def start(self):
        self.state = "starting"
        self.recording_seconds = None
        self.overflows = 0
        self.recording_result = None
        self.integrity.set("")
        self.integrity_label.configure(fg=MUTED)
        self.path = None
        self.started_at = None
        self.timer.set("00:00:00")
        self.status.set("マイクを準備中…")
        self.detail.set("")
        self.stop = RecordingStop()
        self.worker = threading.Thread(
            target=record_audio, args=(self.args, self.stop, self.messages),
            daemon=False,
        )
        self.draw()
        self.worker.start()

    def request_stop(self):
        self.stop.set()
        self.state = "stopping"
        self.status.set("録音終了・WAVファイル保存中…")
        self.draw()

    def start_transcription(self, path):
        self.path = path
        self.state = "transcribing"
        self.started_at = time.monotonic()
        self.stop = threading.Event()
        self.timer.set("00:00:00")
        self.status.set("Whisperで文字起こし中…")
        self.detail.set(path.name + "\n" + self.args.whisper_model.name)
        self.worker = threading.Thread(
            target=transcribe_audio,
            args=(self.args, path, self.stop, self.messages),
            daemon=False,
        )
        self.draw()
        self.worker.start()

    def start_minutes(self, transcript, audio):
        self.state = "generating"
        self.started_at = time.monotonic()
        self.stop = threading.Event()
        self.timer.set("00:00:00")
        self.status.set("ローカルLLMを起動中…")
        self.detail.set(transcript.name + "\n" + self.args.llm_model.name)
        session_args = self.args
        if self.recording_result is not None and self.recording_result["warning"]:
            # Preserve the evidence for a suspect recording, even if deletion
            # was requested on the command line.
            session_args = argparse.Namespace(**vars(self.args))
            session_args.delete_audio = False
            session_args.delete_transcript = False
        self.worker = threading.Thread(target=generate_minutes,
            args=(session_args, transcript, audio, self.stop, self.messages),
            daemon=False)
        self.draw()
        self.worker.start()

    def poll(self):
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "started":
                    self.path, self.started_at = value
                    if self.stop.is_set():
                        self.state = "stopping"
                    else:
                        self.state = "recording"
                        self.status.set("録音中 — もう一度押すと終了")
                    self.detail.set(self.path.name)
                elif kind == "recording_progress":
                    elapsed, captured, overflows = value
                    missing = max(0.0, elapsed - captured)
                    self.integrity.set(f"WAV収録：{format_duration(captured)} / "
                                       f"オーバーフロー：{overflows} 回\n"
                                       f"不足（推定）：{missing:.2f} 秒")
                    warned = overflows > 0 or missing > self.args.recording_tolerance
                    self.integrity_label.configure(fg="#b42318" if warned else MUTED)
                elif kind == "done":
                    path, stats = value
                    seconds, overflows = stats["seconds"], stats["overflows"]
                    self.recording_result = stats
                    self.state = "done"
                    self.started_at = None
                    self.timer.set(format_duration(seconds))
                    self.status.set("録音に異常の可能性があります" if stats["warning"]
                                    else "WAVファイルを保存しました")
                    self.detail.set(path.name)
                    self.recording_seconds = seconds
                    self.overflows = overflows
                    summary = recording_summary(stats)
                    self.integrity.set(summary)
                    self.integrity_label.configure(fg="#b42318" if stats["warning"] else MUTED)
                    self.draw()
                    print(summary, flush=True)
                    if stats["warning"] and not self.closing:
                        detail = (summary + "\n\n音声欠落の可能性があります。"
                                  "\n録音ファイルは保存済みです。診断ログも確認してください。")
                        if self.args.record_only:
                            messagebox.showwarning("録音の異常", detail, parent=self.root)
                        elif messagebox.askyesno("録音の異常",
                                detail + "\n\nこのまま文字起こしを続行しますか？"
                                "\n（いいえ：録音のみ保存し、文字起こししない）",
                                default="no", parent=self.root):
                            self.start_transcription(path)
                        else:
                            self.status.set("録音のみ保存 — 文字起こしを中止")
                    elif not self.closing and not self.args.record_only:
                        self.start_transcription(path)
                elif kind == "transcript_done":
                    path, elapsed = value
                    self.state = "done"
                    self.started_at = None
                    self.timer.set(format_duration(elapsed))
                    self.status.set("文字起こし完了")
                    self.detail.set(path.name + (
                        f"\n録音時間：{format_duration(self.recording_seconds)}"
                        if self.recording_seconds is not None else "") + (
                        f"\n録音バッファの取りこぼし：{self.overflows} 回"
                        if self.overflows else ""))
                    if not self.closing and not self.args.transcribe_only:
                        self.start_minutes(path, self.path)
                elif kind == "llm_ready":
                    self.status.set("ローカルLLMで議事録生成中…")
                    self.started_at = time.monotonic()
                elif kind == "minutes_done":
                    path, elapsed, n_in, n_out, warnings = value
                    self.state = "done"
                    self.started_at = None
                    self.timer.set(format_duration(elapsed))
                    self.status.set("議事録作成完了")
                    detail = f"{path.name}\n入力：{n_in} / 出力：{n_out} tokens"
                    if warnings:
                        detail += "\n中間ファイルを削除できませんでした。"
                        print("\n".join(warnings), flush=True)
                    self.detail.set(detail)
                elif kind == "minutes_cancelled":
                    self.state = "idle"
                    self.started_at = None
                    self.status.set("議事録生成を中止しました")
                    self.detail.set(value.name + "（保存済み）")
                elif kind == "minutes_error":
                    error, transcript = value
                    self.state = "error"
                    self.started_at = None
                    self.status.set("議事録生成エラー")
                    self.detail.set(transcript.name + "（保存済み）")
                    self.draw()
                    if not self.closing:
                        messagebox.showerror("議事録生成エラー",
                            error + f"\n\n文字起こしファイル：\n{transcript}",
                            parent=self.root)
                elif kind == "transcript_cancelled":
                    self.state = "idle"
                    self.started_at = None
                    self.status.set("文字起こしを中止しました")
                    self.detail.set(value.name + "（保存済み）")
                elif kind == "transcript_error":
                    error, audio = value
                    self.state = "error"
                    self.started_at = None
                    self.status.set("文字起こしエラー")
                    self.detail.set(audio.name + "（音声は保存済み）")
                    self.draw()
                    if not self.closing:
                        messagebox.showerror("文字起こしエラー",
                            error + f"\n\n音声ファイル：\n{audio}",
                            parent=self.root)
                elif kind == "error":
                    error, saved = value
                    self.state = "error"
                    self.started_at = None
                    self.status.set("録音エラー — 押すと再試行")
                    self.detail.set(str(saved.name) if saved else "")
                    self.draw()
                    detail = error
                    if saved:
                        detail += f"\n\n途中の録音を保存しました：\n{saved.resolve()}"
                    if not self.closing:
                        messagebox.showerror("録音エラー", detail, parent=self.root)
                self.draw()
        except queue.Empty:
            pass
        if self.started_at is not None:
            self.timer.set(format_duration(time.monotonic() - self.started_at))
        if self.closing and (self.worker is None or not self.worker.is_alive()):
            self.root.destroy()
            return
        self.root.after(80, self.poll)

    def close(self):
        if self.closing:
            return
        if self.state in ("transcribing", "generating"):
            if not messagebox.askyesno("終了",
                    "処理を中止しますか？\n録音・文字起こし済みのファイルは残ります。",
                    parent=self.root):
                return
            self.closing = True
            self.stop.set()
            self.status.set("処理を中止中…")
            return
        if self.worker is not None and self.worker.is_alive():
            if self.state != "stopping" and not messagebox.askyesno(
                    "終了", "録音を終了してWAVファイルを保存しますか？",
                    parent=self.root):
                return
            self.closing = True
            self.request_stop()
        else:
            self.root.destroy()


def parse_device(value):
    try:
        return int(value)
    except ValueError:
        return value


def parse_args():
    parser = argparse.ArgumentParser(description="AI Minutes v0.4 / offline meeting minutes")
    parser.add_argument("--output-dir", type=Path, default=Path("."),
                        help="保存先（既定：カレントディレクトリ）")
    parser.add_argument("--qr-image", type=Path,
                        help="QR画像のPNGパス（既定：スクリプトと同じ場所のqr.png。なくても動作）")
    parser.add_argument("--recording-tolerance", type=float, default=1.0,
                        help="経過時間とWAV時間の許容絶対差（秒、既定1.0）")
    parser.add_argument("--device", type=parse_device,
                        help="入力デバイスの番号または名前（既定：OS標準）")
    parser.add_argument("--sample-rate", type=int, default=16000,
                        help="サンプリング周波数 Hz（既定：16000）")
    parser.add_argument("--list-devices", action="store_true",
                        help="オーディオデバイス一覧を表示して終了")
    if os.name == "nt":
        default_exe = Path(r"C:\whisper\whisper-cli.exe")
        default_model = Path(r"C:\whisper\ggml-small.bin")
    else:
        default_exe = Path("~/whisper.cpp/build/bin/whisper-cli")
        default_model = Path("~/whisper.cpp/models/ggml-small.bin")
    parser.add_argument("--whisper-exe", type=Path, default=default_exe,
                        help="whisper-cliの実行ファイル")
    parser.add_argument("--whisper-model", type=Path, default=default_model,
                        help="Whisperモデルファイル")
    parser.add_argument("--whisper-device", choices=["cpu", "cuda", "gpu"],
                        default="cpu" if os.name == "nt" else "cuda",
                        help="cpu: GPU無効 / cuda,gpu: GPU使用を許可")
    parser.add_argument("--whisper-threads", "--threads", type=int, default=4,
                        help="WhisperのCPUスレッド数")
    parser.add_argument("--language", default="ja", help="音声認識言語")
    parser.add_argument("--whisper-prompt", default="",
                        help="Whisperへの人名・専門用語などのヒント")
    parser.add_argument("--record-only", action="store_true",
                        help="録音のみ（文字起こしを行わない）")
    parser.add_argument("--audio-file", type=Path,
                        help="録音済みWAVを文字起こし（録音を省略）")
    if os.name == "nt":
        llama_default = Path(r"C:\llm\llama.cpp\llama-server.exe")
        llm_default = Path(r"C:\llm\google_gemma-3-12b-it-Q4_K_M.gguf")
    else:
        llama_default = Path("~/llm/llama.cpp/build/bin/llama-server")
        llm_default = Path("~/llm/google_gemma-3-12b-it-Q4_K_M.gguf")
    parser.add_argument("--llama-exe", type=Path, default=llama_default)
    parser.add_argument("--llm-model", type=Path, default=llm_default)
    parser.add_argument("--ngl", type=int, default=0 if os.name == "nt" else 99)
    parser.add_argument("--llm-threads", type=int, default=4)
    parser.add_argument("--ctx-size", type=int, default=16384)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--ubatch-size", type=int, default=128)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--timeout", type=int, default=7200)
    parser.add_argument("--startup-timeout", type=int, default=300)
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--split-mode", choices=["none", "layer", "row", "tensor"])
    parser.add_argument("--tensor-split")
    parser.add_argument("--additional-prompt", default="")
    parser.add_argument("--additional-prompt-file", type=Path)
    parser.add_argument("--prompt-file", type=Path, help="基本プロンプトの置き換え")
    parser.add_argument("--transcribe-only", action="store_true")
    parser.add_argument("--transcript-file", type=Path, help="文字起こし済みTXTから開始")
    parser.add_argument("--delete-audio", action="store_true")
    parser.add_argument("--delete-transcript", action="store_true")
    args = parser.parse_args()
    if args.audio_file and args.transcript_file:
        parser.error("--audio-file と --transcript-file は同時に指定できません")
    if args.transcript_file and (args.record_only or args.transcribe_only):
        parser.error("--transcript-file は議事録生成モード専用です")
    if args.record_only and args.transcribe_only:
        parser.error("--record-only と --transcribe-only は同時に指定できません")
    if args.delete_audio and args.transcript_file:
        parser.error("--transcript-file では削除するWAVが特定できません")
    if (args.delete_audio or args.delete_transcript) and (args.record_only or args.transcribe_only):
        parser.error("中間ファイル削除は議事録生成時のみ指定できます")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if min(args.llm_threads, args.ctx_size, args.batch_size, args.ubatch_size,
           args.timeout, args.startup_timeout, args.max_tokens) < 1:
        parser.error("LLMの各サイズ・時間・スレッド数は正の値にしてください")
    if args.ubatch_size > args.batch_size:
        parser.error("--ubatch-size は --batch-size 以下にしてください")
    if args.ngl < 0:
        parser.error("--ngl は0以上にしてください")
    if args.whisper_threads <= 0:
        parser.error("--whisper-threads must be positive")
    if args.audio_file and args.record_only:
        parser.error("--audio-file and --record-only cannot be combined")
    if args.sample_rate <= 0:
        parser.error("--sample-rate must be positive")
    if not math.isfinite(args.recording_tolerance) or args.recording_tolerance < 0:
        parser.error("--recording-tolerance は有限の0以上の数値にしてください")
    return args


def main():
    args = parse_args()
    if (args.audio_file is None and args.transcript_file is None) or args.list_devices:
        try:
            import sounddevice as sd
        except (ImportError, OSError) as exc:
            raise SystemExit(
                f"sounddevice を使用できません: {exc}\n"
                "python -m pip install sounddevice\n"
                "Ubuntu: sudo apt install libportaudio2"
            ) from exc
        if args.list_devices:
            print(sd.query_devices())
            return
    args.output_dir = args.output_dir.expanduser().resolve()
    args.whisper_exe = args.whisper_exe.expanduser().resolve()
    args.whisper_model = args.whisper_model.expanduser().resolve()
    if args.audio_file:
        args.audio_file = args.audio_file.expanduser().resolve()
    if not args.record_only and not args.transcript_file:
        for path in (args.whisper_exe, args.whisper_model):
            if not path.is_file():
                raise SystemExit(f"Whisperのファイルが見つかりません：{path}")
    for name in ("llama_exe", "llm_model", "transcript_file", "prompt_file",
                 "additional_prompt_file"):
        path = getattr(args, name)
        if path is not None:
            setattr(args, name, path.expanduser().resolve())
    if not args.record_only and not args.transcribe_only:
        for path in (args.llama_exe, args.llm_model, args.prompt_file,
                     args.additional_prompt_file, args.transcript_file):
            if path is not None and not path.is_file():
                raise SystemExit(f"ファイルが見つかりません：{path}")
    root = tk.Tk()
    RecorderApp(root, args)
    root.mainloop()


if __name__ == "__main__":
    main()
