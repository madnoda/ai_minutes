# AI Minutes — ローカルAIによる議事録作成

マイクでの録音から，Whisperによる文字起こし，ローカルLLMによる議事録作成までを一つのGUIアプリケーションで行うPythonプログラムである．

**Windows 11 / Ubuntu 対応｜GPUなしでも実行可能｜インターネット接続不要（セットアップ完了後）**

AI Minutes v0.4（配布ファイル：`ai_minutes.py`）

> **AI Minutes** is an offline meeting-minutes application for Windows and Ubuntu. It records microphone audio, transcribes it locally with whisper.cpp, and generates Markdown meeting minutes using llama.cpp and a GGUF model. A dedicated GPU is optional. The default prompts and GUI are in Japanese.

## 1. 概要

AI Minutesは，オンライン会議や対面会議の録音から議事録作成までを自動化することを目的としている．

```mermaid
flowchart TD
    A["マイク入力"] --> B["AI Minutes（録音）"]
    B --> C["WAVファイル"]
    C --> D["whisper.cpp / Whisper"]
    D --> E["文字起こし TXT"]
    E --> F["llama-server / ローカルLLM"]
    F --> G["議事録 Markdown"]
```

マイクボタンを押して録音を開始し，会議が終わったら再度ボタンを押すだけである．録音終了後に文字起こしを行い，その結果から議事録を作成する．

- ローカルで処理するため，録音や文字起こしのテキストをクラウドAIに送信する必要がない．
- GPUがないパソコンでも，CPUと十分なメモリがあれば利用できる．
- 録音のみ，文字起こしのみ，既存のWAVやTXTからの処理も可能である．
- 議事録はMarkdown形式で保存する．
- 会議の出席者名や専門用語などを追加プロンプトで指定できる．
- Whisper終了後にllama-serverを起動し，議事録生成後に終了するため，両モデルを常時メモリに保持する必要がない．
- v0.4では，録音の経過時間，WAVの実収録時間，推定不足時間，入力オーバーフロー回数を表示し，録音診断ログを保存する．

AI Minutesは，将来的なAI秘書・ローカルAIエージェントのための第一歩として開発している．現時点で，スケジュール管理や外部カレンダーへの登録は行わない．

## 2. 動作環境と推奨モデル

- Windows 11（x64）またはUbuntuのデスクトップ環境
- Python 3.10以降を推奨（Tkinterを利用できること）
- 録音時はマイクまたはOSから認識できる入力デバイス
- whisper.cpp と llama.cpp（実行ファイルおよびモデル）
- モデルを保存できる十分なストレージ容量

### CPUのみで実行する場合の目安

| メインメモリ | LLMモデル | GGUFファイル容量 |
|---|---|---:|
| 8GB程度 | Gemma 3 4B Q5_K_M | 約2.83GB |
| 12GB以上 | **Gemma 3 12B Q4_K_M（標準）** | 約7.30GB |
| 32GB以上 | Gemma 4 31B Q4_K_M | 約18.3GB |

GGUFファイル容量は配布元の十進表記（GB）であり，OSなどが表示するGiB単位の容量とは異なる場合がある．モデルファイル以外にもOS，KVキャッシュ，推論の作業領域などのメモリが必要である．上記は動作実験に基づく選択の目安であり，すべてのPC・コンテキスト長での動作を保証するものではない．8GBでは短時間の会議から試すとよい．4GBでの動作は未検証である．

音声認識にはCPUの場合はWhisper smallを標準とする．GPUを使用する場合はlarge-v2などのモデルも試すことができる．

### 実験例（約1時間の会議）

第28回のnote記事と同じ実験結果である．[第26回](https://note.com/madnoda/n/n4f1e203fded5)で紹介した約1時間のオンライン会議の録音データをスピーカーで再生し，各PCのマイクで録音した．以下は録音終了から議事録完成までの所要時間である．

| 実行環境 | LLM | 文字起こし | 議事録生成 | 合計 | 議事録の品質（参考） |
|---|---|---:|---:|---:|---:|
| RTX 3060 12GB | Gemma 3 4B | 3分 | 1分 | 4分 | 40点 |
| RTX 3060 12GB | Gemma 3 12B | 3分 | 1分 | 4分 | 60点 |
| Tesla P100 16GB×2 | Gemma 3 4B | 7分 | 37秒 | 8分 | 40点 |
| Tesla P100 16GB×2 | Gemma 3 12B | 8分 | 1分40秒 | 10分 | 60点 |
| Tesla P100 16GB×2 | Gemma 4 31B | 7分 | 8分 | 15分 | 85点 |
| MINIBOOK X（N100，メモリ12GB，CPUのみ） | Gemma 3 4B | 42分 | 15分 | 57分 | 40点 |
| MINIBOOK X（N100，メモリ12GB，CPUのみ） | Gemma 3 12B | 42分 | 45分 | 87分 | 60点 |
| Core Ultra 7 165H（メモリ32GB，CPUのみ，参考） | Gemma 4 31B | 17分 | 98分 | 115分 | 85点 |

LLMの量子化はGemma 3 4BがQ5_K_M，Gemma 3 12BとGemma 4 31BがQ4_K_Mである．録音そのものに要した約1時間は含まない．各工程の時間と合計時間は丸めて表示している．Whisperモデルや録音・文字起こしの結果，入出力トークン数などが異なるため，厳密なハードウェア単体の性能比較ではなく，システム全体の参考値である．Core Ultra 7は32GBメモリのCPUのみの環境での参考測定である．

品質点は第28回のnote原稿に掲載したモデル別の主観的な評価（100点満点）であり，各実行環境で独立に採点したものではない．元音声との完全な照合は行っておらず，文字起こしの品質の影響も含む．小型モデルでは重要事項の欠落や存在しない会議スケジュールの生成などが見られた．正式な議事録として利用する際は，大型モデルでも人間による確認が必要である．

Gemma 3 12BではN100の87分に対してRTX 3060が4分（約22倍の所要時間の比），Gemma 4 31Bでは参考のCore Ultra 7の115分に対してP100×2が15分（約8倍）である．ただし，議事録作成はバッチ処理であり，翌朝までに完成すればよい場合などはCPUのみでも十分に役立つ．

## 3. モデルのダウンロード

以下のモデルは別途ダウンロードする．このリポジトリにはモデルファイルを含めない．

### Whisper

- [Whisperモデル一覧](https://huggingface.co/ggerganov/whisper.cpp/tree/main)
- [ggml-small.bin（標準，多言語版）](https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin)
- [ggml-large-v2.bin（高品質モデルの候補）](https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v2.bin)

日本語を文字起こしする場合，英語専用の `ggml-small.en.bin` ではなく `ggml-small.bin` を選ぶ．

### LLM（GGUF）

| モデル | ファイルの直接ダウンロード |
|---|---|
| Gemma 3 4B Q5_K_M | [google_gemma-3-4b-it-Q5_K_M.gguf](https://huggingface.co/bartowski/google_gemma-3-4b-it-GGUF/resolve/main/google_gemma-3-4b-it-Q5_K_M.gguf) |
| Gemma 3 12B Q4_K_M **（標準）** | [google_gemma-3-12b-it-Q4_K_M.gguf](https://huggingface.co/bartowski/google_gemma-3-12b-it-GGUF/resolve/main/google_gemma-3-12b-it-Q4_K_M.gguf) |
| Gemma 4 31B Q4_K_M | [gemma-4-31B-it-Q4_K_M.gguf](https://huggingface.co/unsloth/gemma-4-31B-it-GGUF/resolve/main/gemma-4-31B-it-Q4_K_M.gguf) |
| Gemma 4 31B Q6_K | [gemma-4-31B-it-Q6_K.gguf](https://huggingface.co/unsloth/gemma-4-31B-it-GGUF/resolve/main/gemma-4-31B-it-Q6_K.gguf) |

配布ページ：

- [Gemma 3 4B（bartowski）](https://huggingface.co/bartowski/google_gemma-3-4b-it-GGUF)
- [Gemma 3 12B（bartowski）](https://huggingface.co/bartowski/google_gemma-3-12b-it-GGUF)
- [Gemma 4 31B（Unsloth）](https://huggingface.co/unsloth/gemma-4-31B-it-GGUF)

モデルの利用規約は配布元で確認する．Gemma 3とGemma 4は同じライセンスとは限らない．

## 4. Windows 11でのセットアップ（CPU版）

### 4.1 Python

[Python公式サイト](https://www.python.org/downloads/windows/)から64ビット版Python 3をインストールする．通常のインストーラーではPATHへの追加とTcl/Tkのインストールを有効にする．

PowerShellで次のコマンドを実行する．

```powershell
python --version
python -m pip install sounddevice
python -m tkinter
```

Tkinterの確認ウィンドウが表示されたら閉じる．

Python側で別途必要なライブラリは基本的に `sounddevice` だけである．AI MinutesはWhisperやLLMの実行ファイルを直接呼び出すため，`openai`，`openai-whisper`，`torch`，`numpy`，`llama-cpp-python` などをインストールする必要はない．

### 4.2 whisper.cpp

[whisper.cpp Releases](https://github.com/ggml-org/whisper.cpp/releases)からWindows x64のCPU版をダウンロードする．使用した版の例：

- [whisper-bin-x64.zip（b5907）](https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip)

ZIPを展開し，whisper-cli.exeと同梱DLLをまとめて `C:\whisper` に置く．前節の `ggml-small.bin` も同じフォルダに置く．

```text
C:\whisper\
    whisper-cli.exe
    ggml-small.bin
    （同梱のDLLなど）
```

### 4.3 llama.cpp

[llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases)からWindows x64のCPU版をダウンロードする．使用した版の例：

- [llama-b13411-bin-win-cpu-x64.zip](https://github.com/ggml-org/llama.cpp/releases/download/b13411/llama-b13411-bin-win-cpu-x64.zip)
- 第28回のnote原稿で紹介する例：[llama-b13368-bin-win-cpu-x64.zip](https://github.com/ggml-org/llama.cpp/releases/download/b13368/llama-b13368-bin-win-cpu-x64.zip)

ZIPを展開し，llama-server.exeと同梱DLLをまとめて `C:\llm\llama.cpp` に置く．標準のGGUFファイルは `C:\llm` に置く．

```text
C:\llm\
    google_gemma-3-12b-it-Q4_K_M.gguf
    llama.cpp\
        llama-server.exe
        （同梱のDLLなど）
```

リリースファイルの名称や提供状況は更新される．指定版が見つからない場合にはリリースページで対応するCPU版を探し，必要なオプションを備えた互換バージョンを使用する．

### 4.4 実行ファイルの確認

```powershell
C:\whisper\whisper-cli.exe --help
C:\llm\llama.cpp\llama-server.exe --help
```

`MSVCP140.dll` や `VCRUNTIME140.dll` が見つからない場合は，[Microsoft Visual C++再頒布可能パッケージ（x64）](https://aka.ms/vc14/vc_redist.x64.exe)をインストールする．

### 4.5 AI Minutesの起動

このリポジトリの `ai_minutes.py` を保存したフォルダに移動する．

```powershell
python ai_minutes.py --list-devices
python ai_minutes.py
```

Windowsでは標準設定でWhisperとLLMの両方をCPUで実行する．llama-serverを別途起動する必要はない．第28回のチャット実験などで起動したllama-serverが残っている場合は，Ctrl+Cで終了してからAI Minutesを起動する．

## 5. Ubuntuでのセットアップ（CPU版）

Ubuntuのターミナルで次を実行する．

### 5.1 必要なパッケージとPython環境

```bash
sudo apt update
sudo apt install -y git build-essential cmake wget libcurl4-openssl-dev libssl-dev \
    python3 python3-venv python3-tk libportaudio2
```

UbuntuではTkinter（`python3-tk`）とPortAudio（`libportaudio2`）が必要である．Pythonのシステム環境を変更しないように仮想環境を使う．

```bash
mkdir -p ~/ai_minutes
cd ~/ai_minutes
python3 -m venv .venv
source .venv/bin/activate
python -m pip install sounddevice
python -m tkinter
```

### 5.2 whisper.cppのビルド

```bash
cd ~
git clone https://github.com/ggml-org/whisper.cpp.git
cd whisper.cpp
cmake -B build -DGGML_CUDA=OFF
cmake --build build --config Release -j 2
sh ./models/download-ggml-model.sh small
~/whisper.cpp/build/bin/whisper-cli --help
```

### 5.3 llama.cppのビルドとモデルのダウンロード

```bash
mkdir -p ~/llm
cd ~/llm
git clone https://github.com/ggml-org/llama.cpp.git
cd llama.cpp
cmake -B build -DGGML_CUDA=OFF
cmake --build build --config Release -j 2
~/llm/llama.cpp/build/bin/llama-server --help

cd ~/llm
wget -c https://huggingface.co/bartowski/google_gemma-3-12b-it-GGUF/resolve/main/google_gemma-3-12b-it-Q4_K_M.gguf
```

ビルド先が既に存在する場合は，既存環境を上書きせず，必要に応じて別のディレクトリを使う．ビルド条件や必要なライブラリはバージョンにより変わる場合がある．

### 5.4 AI Minutesの起動

`ai_minutes.py` を `~/ai_minutes` に保存する．

```bash
cd ~/ai_minutes
source .venv/bin/activate
python ai_minutes.py --list-devices
python ai_minutes.py --whisper-device cpu --ngl 0
```

**UbuntuではGPU利用がデフォルト設定である．CPUのみで使う場合は `--whisper-device cpu --ngl 0` を指定する．**

新しいターミナルを開くたびに `source .venv/bin/activate` を実行してから起動する．

## 6. 基本操作

1. AI Minutesを起動する．
2. 円形のマイクボタンをクリックして録音を開始する（録音中は赤色）．
3. 会議終了後，再度クリックして録音を停止する．
4. 自動的にWhisperで文字起こしし，その後LLMで議事録を生成する．
5. 「議事録作成完了」と表示されたらMarkdownファイルを確認する．

最初は10～30秒程度の音声で試し，録音が正常に行われることを確認する．オンライン会議の再生音声を直接取得する機能はない．会議音声がマイクに入るか，OSが提供する適切な入力デバイスを選択する必要がある．

### 処理を分けて実行する

以下はWindowsのPowerShellの例である．UbuntuのCPU実行では，文字起こし・議事録生成時に必要に応じて `--whisper-device cpu --ngl 0` を追加する．

| 操作 | コマンド |
|---|---|
| マイク一覧 | `python ai_minutes.py --list-devices` |
| 録音から議事録まで | `python ai_minutes.py` |
| 録音のみ | `python ai_minutes.py --record-only` |
| 録音→文字起こしのみ | `python ai_minutes.py --transcribe-only` |
| 既存WAV→文字起こし→議事録 | `python ai_minutes.py --audio-file sample.wav` |
| 既存WAV→文字起こしのみ | `python ai_minutes.py --audio-file sample.wav --transcribe-only` |
| 既存TXT→議事録のみ | `python ai_minutes.py --transcript-file sample.txt` |

`sample.wav`，`sample.txt` は実際の入力ファイル名に置き換える．ファイルを指定したモードでもGUIが起動し，自動で処理を開始する．入力WAVは原則として16kHz，16bit，モノラルPCMを推奨する．MP3の直接入力・変換は本アプリの機能としてはサポートしていない．

例えば会議室では録音だけを行い，自宅で文字起こし・議事録作成を行うこともできる．別の高性能PCへWAVを移して処理することも可能である．ファイル移動は所属組織の情報管理ルールに従う．

## 7. 使用するモデルやGPUを変更する

### 7.1 小容量メモリのPC（Windows，Gemma 3 4B）

`google_gemma-3-4b-it-Q5_K_M.gguf` を `C:\llm` に保存した場合：

```powershell
python ai_minutes.py --llm-model "C:\llm\google_gemma-3-4b-it-Q5_K_M.gguf" --ctx-size 4096 --max-tokens 1024
```

### 7.2 大容量メモリのPC（Windows，Gemma 4 31B）

```powershell
python ai_minutes.py --llm-model "C:\llm\gemma-4-31B-it-Q4_K_M.gguf" --ctx-size 16384
```

上記4B・31Bの例はCPUで実行する設定である．メモリが不足する場合は，コンテキスト長やバッチサイズを小さくする．コンテキストには入力文・プロンプト・出力のすべてが収まる必要がある．長い会議の文字起こしを自動分割して処理する機能はない．

### 7.3 NVIDIA GPUを使用する場合（Ubuntuの例）

NVIDIAドライバ，GPUに対応するCUDA Toolkit，CUDA対応のwhisper.cppとllama.cppが必要である．CPU版の代わりにCUDA版をビルドする．

- [whisper.cppの公式ドキュメント](https://github.com/ggml-org/whisper.cpp)
- [llama.cppのビルド手順](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md)

CUDA有効化の例（各ソースのルートで実行）：

```bash
cmake -B build-cuda -DGGML_CUDA=ON
cmake --build build-cuda --config Release -j 4
```

RTX 3060では必要に応じて `-DCMAKE_CUDA_ARCHITECTURES=86`，Tesla P100では `-DCMAKE_CUDA_ARCHITECTURES=60` を構成時に指定する．P100はPascal世代なので，sm_60に対応するCUDA Toolkitとソースのバージョンを使用する．GPUを利用するには構築したCUDA版のパスを明示する．

Whisper large-v2は次のようにダウンロードできる．

```bash
cd ~/whisper.cpp
sh ./models/download-ggml-model.sh large-v2
```

RTX 3060（VRAM 12GB）でGemma 3 12Bを利用する例：

```bash
cd ~/ai_minutes
source .venv/bin/activate
python ai_minutes.py \
    --whisper-exe ~/whisper.cpp/build-cuda/bin/whisper-cli \
    --whisper-model ~/whisper.cpp/models/ggml-large-v2.bin \
    --whisper-device cuda \
    --llama-exe ~/llm/llama.cpp/build-cuda/bin/llama-server \
    --llm-model ~/llm/google_gemma-3-12b-it-Q4_K_M.gguf \
    --ngl 99 --llm-threads 6 --whisper-threads 6 --ctx-size 16384
```

Tesla P100 16GB×2でGemma 4 31B Q6_Kを利用する例（GGUFを `~/llm` に保存）：

```bash
python ai_minutes.py \
    --whisper-exe ~/whisper.cpp/build-cuda/bin/whisper-cli \
    --whisper-model ~/whisper.cpp/models/ggml-large-v2.bin \
    --whisper-device cuda \
    --llama-exe ~/llm/llama.cpp/build-cuda/bin/llama-server \
    --llm-model ~/llm/gemma-4-31B-it-Q6_K.gguf \
    --ngl 99 --split-mode layer --tensor-split 1,1 \
    --llm-threads 6 --whisper-threads 6 --ctx-size 24576
```

`--ngl 99` は可能な限りGPUへレイヤーをオフロードする設定例である．VRAMが不足する場合は値を下げてCPUとGPUに分配する，あるいは小さい量子化モデルに変更するなどの調整が必要である．Windowsでも対応するGPU版の実行ファイルを用意し，実行ファイルのパスと `--whisper-device`，`--ngl` を指定できる．

## 8. プロンプトの変更

既定の議事録生成プロンプトは，技術会議の議事録として発表内容，数値，質疑応答，合意事項，未解決事項，次のアクションなどを整理するように設計している．

参加者名や専門用語を補足する例：

```powershell
python ai_minutes.py --additional-prompt "参加者：田中，佐藤。専門用語：ハロー軌道，ヒル方程式。"
```

補足情報が多いときはUTF-8のテキストファイルに書いて指定する．

```powershell
python ai_minutes.py --additional-prompt-file meeting_info.txt
```

基本プロンプト全体を置き換える場合：

```powershell
python ai_minutes.py --prompt-file my_prompt.txt
```

Whisperに固有名詞などのヒントを与える場合：

```powershell
python ai_minutes.py --whisper-prompt "ハロー軌道，ヒル方程式，フォーメーションフライト"
```

## 9. 主なコマンドラインオプション

すべてのオプションは以下で確認できる．

```bash
python ai_minutes.py --help
```

### 録音・入力・保存先

| オプション | 説明 | 既定値 |
|---|---|---|
| `--output-dir DIR` | 新しい録音ファイル（およびログ）の保存先 | カレントディレクトリ |
| `--device ID_OR_NAME` | 入力デバイス番号または名称 | OSの既定 |
| `--sample-rate N` | 録音サンプリング周波数 | 16000 Hz |
| `--list-devices` | 入力デバイス等の一覧を表示して終了 | 無効 |
| `--recording-tolerance SEC` | 経過時間とWAV収録時間の許容絶対差 | 1.0秒 |
| `--qr-image PATH` | GUIに表示する任意のPNG画像 | スクリプトと同じ場所のqr.png（なくても動作） |
| `--record-only` | 録音のみ | 無効 |
| `--transcribe-only` | 文字起こしまで（議事録なし） | 無効 |
| `--audio-file PATH` | 既存WAVから処理 | 未指定 |
| `--transcript-file PATH` | 既存TXTから議事録作成 | 未指定 |

### Whisper

| オプション | 説明 | 既定値 |
|---|---|---|
| `--whisper-exe PATH` | whisper-cliのパス | 下表参照 |
| `--whisper-model PATH` | 音声認識モデル | ggml-small.bin |
| `--whisper-device cpu/cuda/gpu` | CPUのみ／GPU使用を許可 | Windows: cpu / Ubuntu: cuda |
| `--whisper-threads N` | WhisperのCPUスレッド数 | 4 |
| `--language LANG` | 音声認識の言語 | ja |
| `--whisper-prompt TEXT` | 音声認識へのヒント | なし |

### LLM・プロンプト

| オプション | 説明 | 既定値 |
|---|---|---|
| `--llama-exe PATH` | llama-serverのパス | 下表参照 |
| `--llm-model PATH` | GGUFモデルのパス | Gemma 3 12B Q4_K_M |
| `--ngl N` | GPUオフロード層数 | Windows: 0 / Ubuntu: 99 |
| `--llm-threads N` | LLMのCPUスレッド数 | 4 |
| `--ctx-size N` | コンテキスト長 | 16384 |
| `--batch-size N` | バッチサイズ | 256 |
| `--ubatch-size N` | マイクロバッチサイズ | 128 |
| `--max-tokens N` | 最大出力トークン数 | 4096 |
| `--port N` | ローカルサーバーのポート番号 | 8080 |
| `--timeout SEC` | 推論のタイムアウト | 7200秒 |
| `--startup-timeout SEC` | サーバー起動待ち | 300秒 |
| `--split-mode MODE` | GPU分割方法 | llama.cppの既定値 |
| `--tensor-split LIST` | GPUへの配分（例：1,1） | 未指定 |
| `--additional-prompt TEXT` | 追加プロンプト | なし |
| `--additional-prompt-file PATH` | UTF-8の追加プロンプトファイル | 未指定 |
| `--prompt-file PATH` | 既定プロンプトの置き換え | 未指定 |
| `--delete-audio` | 議事録の正常保存後に入力WAVを削除 | 無効 |
| `--delete-transcript` | 議事録の正常保存後に文字起こしTXTを削除 | 無効 |

削除オプションは原本を不要と判断した場合のみ使用する．録音診断で異常が検出された録音のセッションでは証拠保全のため削除が行われない．TXT入力時に `--delete-audio` は指定できない．

### 既定のファイルパス

| 項目 | Windows | Ubuntu |
|---|---|---|
| whisper-cli | `C:\whisper\whisper-cli.exe` | `~/whisper.cpp/build/bin/whisper-cli` |
| Whisperモデル | `C:\whisper\ggml-small.bin` | `~/whisper.cpp/models/ggml-small.bin` |
| llama-server | `C:\llm\llama.cpp\llama-server.exe` | `~/llm/llama.cpp/build/bin/llama-server` |
| LLMモデル | `C:\llm\google_gemma-3-12b-it-Q4_K_M.gguf` | `~/llm/google_gemma-3-12b-it-Q4_K_M.gguf` |

## 10. 出力ファイルと録音診断

例：2026年12月24日10時30分00秒に録音を開始した場合

```text
audio_20261224103000.wav
audio_20261224103000.recording.log
audio_20261224103000.txt
minutes_20261224103000.md
```

録音は既定で16kHz，16bit，モノラルPCM WAVである．文字起こしと議事録は入力ファイルと同じフォルダに作成される．`--output-dir` は新規録音の保存先指定で，既存ファイルを入力する場合の出力先を変更するものではない．

録音に異常の可能性があれば，GUIに警告を表示する．診断ログには経過時間，実収録時間，オーバーフロー回数などが記録される．経過時間とWAV長の差は欠落の**推定値**であり，すべての録音不良を検出できるわけではない．異常のある音声は保存され，自動処理を続けるかどうか確認される．

既存の出力ファイルは上書きしない．生成が途中で終了した場合は，結果が得られていれば `minutes_....partial.md` を保存する場合がある．LLMの処理時間と入出力トークン数はコンソールと完了時のGUI（トークン数等）に表示される．

## 11. トラブルシューティング

| 症状 | 確認事項 |
|---|---|
| マイクを利用できない | OSのマイク利用許可，`--list-devices`，`--device`，PortAudioを確認．内蔵マイク等が16kHz入力に対応するか確認． |
| Tkinterが起動しない | WindowsのTcl/TkまたはUbuntuの `python3-tk` を確認．GUIデスクトップ環境が必要． |
| DLLがない | WindowsのMicrosoft Visual C++再頒布可能パッケージ（x64）をインストール． |
| モデル・実行ファイルがない | 既定のパスを確認するか，対応するパス指定オプションを利用． |
| 8080番ポートが使用中 | 既に起動しているllama-serverを終了するか，`--port 8081` などを指定． |
| メモリ不足 | 小さいモデル，短いコンテキスト，少ないバッチサイズを試す． |
| 議事録が途中で終了する | 入力・出力がコンテキスト長に収まるか，`--max-tokens` と `--timeout` を確認． |
| 録音が途中で欠落する | .recording.log，オーバーフロー，スリープ設定，バックグラウンド処理などを確認． |
| unknown option と表示される | whisper-cli / llama-serverの版を確認し，必要なオプションに対応する版を利用． |

AI Minutesは `127.0.0.1` のローカルサーバーを自身で起動・終了する．別途サーバーを起動しておく必要はない．長時間の処理中はスリープしないように設定する．

## 12. 注意事項

- 音声認識およびLLMは誤認識や誤情報を生成することがある．議事録は叩き台として使用し，重要な数値・決定事項・担当者・期限は原音や文字起こしに戻って確認する．
- ローカル処理であっても，OneDriveなどで同期される場所に保存すると外部へ転送される場合がある．会議資料の取扱い規則に従う．
- 録音の許可，個人情報・機密情報の取扱いは利用者の責任で確認する．
- ハードウェアやモデル，依存プログラムのバージョンにより動作や処理時間が変わる．

## 13. ライセンス

AI Minutesのソースコードは **Apache License 2.0** で公開する．

Copyright (c) 2026 Atsushi Noda

詳細は [LICENSE](LICENSE) を参照のこと．

本ライセンスは本リポジトリのAI Minutesのソースコードに適用される．whisper.cpp，llama.cpp，sounddevice，Whisper・Gemmaのモデル等にはそれぞれのライセンス・利用規約が適用される．実行ファイルやモデルは各配布元から取得する．

## 14. 関連リンク・作者

- [whisper.cpp](https://github.com/ggml-org/whisper.cpp)
- [llama.cpp](https://github.com/ggml-org/llama.cpp)
- [sounddevice](https://python-sounddevice.readthedocs.io/en/latest/installation.html)
- [note — madnoda](https://note.com/madnoda)
- [第27回 ローカルLLM入門 ― まずGPUを買うところから？](https://note.com/madnoda/n/n2e9e2eca1ae4)

作者：Atsushi Noda（@madnoda）

動作報告，不具合報告，改良提案を歓迎する．GitHubのIssuesを使用する．機密情報や実際の会議音声・議事録は投稿しないこと．
