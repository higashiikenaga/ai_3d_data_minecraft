# VLM設計ループ (mc3d design / /ai3d build)

画像を見られるAI(VLM)が、ノードのJSON([NODES.md](NODES.md))を書いて建築を設計し、
**完成予想図を見本と見比べて直す**のをくり返します。

```
プロンプト ─▶ 見本画像 (SDXL-Turbo / 無料API)
          ─▶ VLM がノードJSONを書く ─▶ ビルドできなければエラーを返して直させる
          ─▶ 斜めからの完成予想図を描画 ─▶ VLM が見本と比べて直す (最大 N 回、満足したら DONE)
          ─▶ .schem
```

```bash
mc3d design "a medieval stone house with a red roof" -o output/house.schem
mc3d design "a japanese pagoda" --iterations 4
mc3d design "a lighthouse" --image my_sketch.png      # 自分の画像を見本にする
mc3d design "a barn" --reference none                  # 見本なし(テキストだけで設計)
```

出力: `house.schem`、最終のノード `house.json` (`mc3d build` で手直し・再生成できます)、
斜めからの完成予想図 `house_iso.png`、各回の途中経過 `house_iter1.png` / `house_iter1.json` など。

ゲーム内では `/ai3d build <プロンプト> [--iterations N]` で同じことができます。

## VLM の用意

OpenAI 互換の API(`/v1/chat/completions` で画像を受け付けるもの)なら何でも使えます。
既定は **Ollama** (`http://localhost:11434/v1`、モデル `qwen2.5vl:7b`) です。

### Ollama (Windows / Linux、いちばん簡単)

```bat
rem https://ollama.com からインストール後
ollama pull qwen2.5vl:7b
mc3d design "a small castle"
```

別のモデルを使う場合:

```bat
ollama pull gemma3:12b
mc3d design "a small castle" --vlm-model gemma3:12b
rem または環境変数で
set MC3D_VLM_MODEL=gemma3:12b
```

### その他

| 方法 | 設定 |
|---|---|
| vLLM | `vllm serve Qwen/Qwen2.5-VL-7B-Instruct-AWQ --dtype half` → `--vlm-url http://localhost:8000/v1 --vlm-model Qwen/Qwen2.5-VL-7B-Instruct-AWQ` |
| LM Studio / llama.cpp server | 表示されるURL (`.../v1`) とモデル名を指定 |
| クラウドAPI | `MC3D_VLM_URL`, `MC3D_VLM_MODEL`, `MC3D_VLM_API_KEY` を設定 |

生成サーバーで使う場合は `mc3d serve --vlm-url ... --vlm-model ...` で指定します(既定は上と同じ)。

## V100 16GB での注意

- VLM (7B を4bit程度に軽量化して約6〜9GB) と TRELLIS (約8〜12GB) は**同時には載りません**。
  `/ai3d build` だけを使うなら `mc3d serve --backend cloud` (TRELLIS を読み込まない) で起動するか、
  `--no-warmup` で起動して TRELLIS を使わないようにしてください
- Ollama は使っていないモデルを数分で GPU から下ろすので、SDXL-Turbo との交互利用はできます
- V100 は bf16 非対応のため、vLLM では `--dtype half` を指定します
- 数値は目安で、実測ではありません

## 調整のコツ

- 小さいモデルほどノードの書き間違いが増えます。エラーは自動で返して最大2回直させます
- 直しが逆効果になることもあるので、途中経過の `_iterN.png` を見て良い回の `_iterN.json` を
  `mc3d build` で使うこともできます
- プロンプト(`mc3d/vlm/prompts.py`)は英語です。小型モデルは英語の指示の方が安定します
