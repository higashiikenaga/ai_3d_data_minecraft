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

## 小型モデルでも壊れにくくする仕組み

2B〜7B 級のモデルは、長いJSONを書き切れなかったり、存在しないノード名を書いたりしがちです。
そこで次の2つを入れています。

### 1. 構造化出力 (JSONスキーマで形を強制)

全ノードの書き方を表す JSON スキーマ(`mc3d/nodes/schema.py`)をサーバーに渡し、
**スキーマに合わない出力はそもそも生成させません**(括弧の閉じ忘れ、未知の op、座標の個数違い、
必須項目の抜けがなくなります)。Ollama、vLLM、llama.cpp、LM Studio の `response_format` を使います。

- ブロック名と式の中身は自由な文字列のままなので、意味の間違いは従来どおりビルド時に検出して、
  エラーを返して直させます
- サーバーがスキーマを受け付けない場合(HTTP 400/422)は、自動で通常の出力に切り替えて続行します
- 切るには `--no-structured` (または `MC3D_VLM_STRUCTURED=0`)
- スキーマの確認: `mc3d schema`(初回の設計用)、`mc3d schema --patch`(修正用)。
  vLLM などで手動設定したいときにも使えます

### 2. 差分編集 (変更点だけを書かせる)

見直しの回では、JSON 全体を書き直させず、**小さなパッチ**だけを出させます。

```json
{"analysis": "屋根が平らで、窓が少ない",
 "done": false,
 "set": {"w": 13},
 "edits": [
   {"action": "update",  "id": "roof", "fields": {"block": "dark_oak_stairs", "overhang": 2}},
   {"action": "replace", "id": "roof", "node": {"op": "hip_roof", "on": "walls", "block": "oak_stairs"}},
   {"action": "add",     "node": {"id": "chimney", "op": "box", "at": [8, 8, 2], "size": [1, 5, 1], "block": "bricks"},
                         "after": "roof", "into": "out"},
   {"action": "remove",  "id": "door"}
 ]}
```

| 項目 | 説明 |
|---|---|
| `analysis` | 見本との違い(1〜3文)。先に書かせることで、小型モデルでも考えてから直せる |
| `done` | `true` で完了(編集があれば適用してから終了) |
| `set` | パラメータの変更・追加 |
| `update` | ノードの項目を上書き(`null` で項目を削除。`id` は変更不可) |
| `replace` | ノードを丸ごと入れ替え |
| `add` | 新しいノードを追加(`after` で位置、`into` で union の入力にも追加) |
| `remove` | ノードを削除(union の入力からも自動で外す。出力ノードは削除不可) |

パッチが適用できない・ビルドできない場合は、理由を返して最大2回まで言い直させます。
それでもだめなら、直前の設計をそのまま採用します。
モデルが従来どおり全体の JSON や `DONE` と返しても受け付けます。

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

- 小さいモデルほどノードの書き間違いが増えます。構造化出力と差分編集で減らしていますが、
  最初の設計は大きめのモデル、見直しだけ小型モデル、のように使い分けるのも手です
  (`mc3d serve --vlm-model` は1つなので、使い分けは今は `mc3d design --vlm-model` を2回に分けて行います)
- 直しが逆効果になることもあるので、途中経過の `_iterN.png` を見て良い回の `_iterN.json` を
  `mc3d build` で使うこともできます
- プロンプト(`mc3d/vlm/prompts.py`)は英語です。小型モデルは英語の指示の方が安定します
