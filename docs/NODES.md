# ノードビルダー (mc3d build)

Blender のジオメトリノードのように、**ノードの組み合わせ(JSON)で建築を組み立てて** `.schem` にします。
3D生成AIと違い、壁・屋根・窓・ドアのような構造が正確に出ます。
このファイルは、後で LLM にノードを書かせるときのプロンプト(仕様書)としても使えるように書いています。

```bash
mc3d build examples/house.json -o output/house.schem
mc3d build examples/house.json --set floors=3 --set w=15     # パラメータを変えて再生成
```

## 基本ルール

- 座標: **+x = 東, +y = 上, +z = 南** (マイクラと同じ)。単位はブロック
- `nodes` は上から順に実行され、`id` を付けたノードは**後のノードから参照**できる
- 最後のノード(または `"output": "id"`)が完成品
- 子ノードは `"of": "id"` のような参照か、`"of": {"op": ...}` のように直接書く(インライン)
- 数値の欄には式が書ける: `"w*2+1"`, `"floor_h*floors"`, `"max(w, d)"`, `"a if a > 3 else 3"`
- 式の中では `params` と、作ったノードの寸法 `<id>.x0 y0 z0 x1 y1 z1 w h d` が使える
- `array` の子(インライン)では繰り返し番号 `i` (0から) が使える
- ブロック名は `stone_bricks` のように書く(`minecraft:` は省略可)。状態は `oak_log[axis=x]`
- `union` は後の入力が上書きする。`air` ブロックは上書き時に**削る**

```json
{
  "params": {"w": 11, "d": 9},
  "nodes": [
    {"id": "walls", "op": "box", "size": ["w", 6, "d"], "hollow": true, "ceiling": false, "block": "stone_bricks"},
    {"id": "roof",  "op": "gable_roof", "on": "walls", "block": "spruce_stairs", "gable": "spruce_planks"},
    {"id": "out",   "op": "union", "inputs": ["walls", "roof"]}
  ]
}
```

## ノード一覧

### 形を作る

| op | 主な欄 | 説明 |
|---|---|---|
| `box` | `size:[w,h,d]`, `at:[x,y,z]`(最小の角, 既定0), `block`, `hollow`, `floor`(true), `ceiling`(true) | 直方体。`hollow` で中空(壁・床・天井だけ) |
| `cylinder` | `at:[cx,y,cz]`(底面の中心), `radius`, `height`, `block`, `hollow`, `thickness`(1) | 縦の円柱 |
| `sphere` | `at:[cx,cy,cz]`(中心), `radius`, `block`, `hollow`, `thickness`, `part`: `full`/`top`/`bottom` | 球。`top` でドーム |
| `line` | `from:[x,y,z]`, `to:[x,y,z]`, `block` | 直線 |
| `air` | `size`, `at` | 削るための空間(`union` の後ろに置く) |

### 配置・変形

| op | 主な欄 | 説明 |
|---|---|---|
| `translate` | `of`, `by:[dx,dy,dz]` | 移動 |
| `rotate` | `of`, `turns`(1=時計回り90°), `center:[cx,cz]`(既定は中心) | 上から見て回転。階段やドアの向きも回る |
| `mirror` | `of`, `axis`: x/y/z, `plane`(既定は端の外側), `keep`(true=元と合成) | 鏡写し。左右対称の建物に |
| `array` | `of`, `count`, `step:[dx,dy,dz]` | 繰り返し。子で `i` が使える |

### 組み合わせ

| op | 主な欄 | 説明 |
|---|---|---|
| `union` | `inputs:[...]` | 合成(後が優先、air は削る) |
| `cut` | `from`, `shape` | `shape` の位置を `from` から削除 |
| `intersect` | `inputs:[a, b, ...]` | a のうち、他すべてと重なる部分だけ残す |
| `replace` | `of`, `from`(ブロック名 or `*`), `to` | ブロックの置き換え |

### マイクラ用の部品

| op | 主な欄 | 説明 |
|---|---|---|
| `gable_roof` | `on`(乗せる先) または `at`+`size:[w,d]`, `block`(階段), `ridge`(棟, 既定は同素材のハーフ), `gable`(妻壁のブロック), `overhang`(1), `axis`: x/z(既定は長辺) | 切妻屋根。階段の向きは自動 |
| `hip_roof` | `on` または `at`+`size`, `block`(階段), `ridge`, `overhang` | 寄棟屋根(四方に傾斜) |
| `windows` | `on`, `faces`(既定 all), `width`(1), `height`(2), `sill`(2), `spacing`(2), `rows`(1), `row_height`, `block`(glass) | 壁に等間隔の窓。`union` で壁より後に置く |
| `door` | `on`, `face`(south), `offset`(中央からのずれ), `y`, `block`(oak_door) | ドア(上下2ブロック、向き自動) |

## 例

- `examples/house.json`: 2階建ての石の家(切妻屋根・窓・ドア・角の柱・床)
- `examples/tower.json`: 丸い塔(矢狭間・胸壁・ドーム)

エラーは `[roof(gable_roof)] unknown node id 'walls2'` のように、どのノードの何が悪いかを表示します。
