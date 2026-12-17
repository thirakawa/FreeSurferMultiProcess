# FOMO260K の zip を取り出すスクリプト

FOMO260K は、セッションごとに1つの zip (`<dataset>/<sub>/<ses>.zip`) で配布されている。
ここのスクリプトは、その zip を **元のディレクトリ構成のまま** (zip の中のパスとファイル名も変えずに) 取り出し、
各 dataset が BIDS のデータセットに近い形になるよう、BIDS 用のファイルを足す ([BIDS との関係](#bids-との関係))。

- Slurm は使わない。zip のあるマシン (クラスタのマスターの `/dataset02/mri_data/FOMO260K`) で、普通に `bash` で実行する。
- zip ごとに `JOBS` 並列で処理する。GNU Parallel は使わず、Python の標準ライブラリだけで動く (マスターに GNU Parallel は入っていない)。
- 途中で止めても (Ctrl-C、ログアウトなど)、もう一度実行すれば続きから処理する。
  ファイルは一時ファイルに書いてから rename するので、書きかけのファイルは残らない。
  長くかかるので、`tmux` か `nohup` の中で実行する。

## スクリプト

3つとも出力の構成は同じで、違うのは取り出すファイルの範囲だけ。

| ファイル | 対象のセッション | 取り出すファイル | 既定の出力先 (`DEST`) |
|---|---|---|---|
| `extract_fomo260k_t1w.sh` | T1w のあるもの | `anat/*_T1w.nii.gz` (run があればすべて) | `/shared_datasets/BrainMRIDatasets/fs_input/FOMO260K/rawdata` |
| `extract_fomo260k_t1w_t2w_flair.sh` | T1w のあるもの (T2w / FLAIR が無くてもよい) | `anat/*_{T1w,T2w,FLAIR}.nii.gz` (run があればすべて) | 同上 |
| `extract_fomo260k_all.sh` | すべて | zip の中身すべて (全モダリティ) | `/shared_datasets/BrainMRIDatasets/FOMO260K_unzipped` |
| `fomo260k_extract.py` | 3つの本体 (直接呼んでもよい。`python3 fomo260k_extract.py -h`) | | |

- `T1c` (造影)、`T1map`、`MP2RAGE`、`UNIT1`、`T2starw` などは T1w / T2w / FLAIR に含めない (`all` では取り出す)。
- 同じ出力先に別のスクリプトを重ねて実行してよい。取り出し済みのファイル (同じサイズのもの) は飛ばし、足りないファイルだけを足す。
  例: `extract_fomo260k_t1w.sh` の後に `extract_fomo260k_t1w_t2w_flair.sh` を実行すると、T2w / FLAIR だけを足す。
- 計算ノードからはマスターの `/dataset02` が見えないので、FreeSurfer の入力は NFS の `/shared_datasets` に置く。

## 使い方

```bash
cd ~/FreeSurferMultiProcess

# 1. 対象と量を確認する (取り出さない)
DRY_RUN=1 bash scripts/fomo260k/extract/extract_fomo260k_t1w_t2w_flair.sh

# 2. 動作確認用: dataset (PTxxx) ごとに 2人ずつ、最初のセッションだけ
PER_DATASET=2 FIRST_SESSION_ONLY=1 bash scripts/fomo260k/extract/extract_fomo260k_t1w.sh

# 3. 一部の dataset だけ / 全員
DATASETS='^PT021_IXI$|^PT027_NKI$' bash scripts/fomo260k/extract/extract_fomo260k_t1w_t2w_flair.sh
bash scripts/fomo260k/extract/extract_fomo260k_t1w_t2w_flair.sh

# 全モダリティ (約 1.7TB)
bash scripts/fomo260k/extract/extract_fomo260k_all.sh
```

| 変数 | 既定値 | 内容 |
|---|---|---|
| `SRC` | `/dataset02/mri_data/FOMO260K` | zip のある場所 |
| `DEST` | 上の表 | 出力先 |
| `JOBS` | 8 | 並列数。速さはディスク (読み: マスターのローカル、書き: NFS) で決まるので、多くしすぎない |
| `DATASETS` | (全部) | dataset を絞る正規表現。dataset は `PT001_ClevelandCCF`、`PT030_OpenNeuro/ds005581` の形 |
| `PER_DATASET` | 0 (全員) | dataset ごとに N人 (被験者) を無作為に選ぶ。同じ `SEED` なら同じ人を選ぶ |
| `GROUP_BY` | `top` | `PER_DATASET` の単位。`top` = PTxxx ごと (OpenNeuro は全体で1つ)、`dataset` = OpenNeuro の ds ごと |
| `SEED` | 0 | `PER_DATASET` の乱数シード |
| `FIRST_SESSION_ONLY` | 0 | 1 = 被験者ごとに最初のセッションだけ (縦断データで同じ人が何度も入らないように) |
| `DRY_RUN` | 0 | 1 = 対象の数と量、出力の例を表示するだけ |

`--rebuild-index` (zip の中身の一覧を作り直す)、`--force` (空き容量が足りなくても続ける) は、スクリプトの引数としてそのまま渡す。

## 出力

```
$DEST/
├── README.md, participants.tsv, mri_info.tsv, mapping.tsv      (元のルートの zip 以外のファイル)
├── PT002_Nigerian_Clinical/                      ← BIDS の1データセット
│   ├── participants.tsv, mri_info.tsv, mapping.tsv, LICENSE.txt      (元のファイル)
│   ├── dataset_description.json, .bidsignore                         (足すファイル)
│   └── sub-71/
│       ├── sub-71_sessions.tsv                                       (足すファイル)
│       ├── ses-01/anat/sub-71_ses-01_T1w.nii.gz
│       └── ses-02/anat/sub-71_ses-02_run-1_T1w.nii.gz, sub-71_ses-02_run-2_T1w.nii.gz
├── PT030_OpenNeuro/
│   ├── LICENSE.txt                               (元のファイル。ds 共通)
│   └── ds005581/                                 ← BIDS の1データセット
│       ├── participants.tsv, mri_info.tsv, mapping.tsv, dataset_description.json, .bidsignore
│       └── sub-01/sub-01_sessions.tsv, sub-01/ses-01/anat/sub-01_ses-01_T1w.nii.gz
└── _extract/                  このスクリプトが作るもの (元のデータには無い)
    ├── sessions.tsv           取り出したセッションの一覧
    ├── zip_index.tsv          zip の中身の一覧 (次回は新しく増えた zip だけを読む)
    └── logs/extract_<mode>_<日時>.tsv     zip ごとの done / skip / error
```

- **構成**: 元の `<dataset>/<sub>/<ses>.zip` を `<dataset>/<sub>/<ses>/` に展開する。zip の中のパス (`<ses>/anat/...`) とファイル名はそのまま。
  OpenNeuro も元どおり `PT030_OpenNeuro/dsXXXXXX/` の下に分ける。
- **メタデータ**: ルートと、対象の dataset のディレクトリにある zip 以外のファイル (`participants.tsv`, `mri_info.tsv`, `mapping.tsv`, `LICENSE.txt`, `README.md` など) をコピーする。
  隠しファイル (`.gitattributes`、ダウンロード時のキャッシュ `.cache/`) はコピーしない。
- **`_extract/sessions.tsv`**: 1行 = 1セッション。実行するたびに行を追加・更新する (前回の行は消さない)。

  | 列 | 内容 |
  |---|---|
  | `dataset`, `participant_id`, `session_id`, `zip` | 元の dataset / 被験者 / セッション / zip (`SRC` からの相対パス) |
  | `session_dir` | 取り出したセッションのディレクトリ (`DEST` からの相対パス) |
  | `n_T1w`, `n_T2w`, `n_FLAIR` | zip の中の T1w / T2w / FLAIR の数 |
  | `T1w`, `T2w`, `FLAIR` | 取り出し済みのファイル (`DEST` からの相対パス。複数あれば `;` 区切り) |
  | `sex`, `age`, `handedness`, `group` | 元の `participants.tsv` の値 |

## BIDS との関係

厳密な BIDS ではないが、元の FOMO260K の構成を保ったまま BIDS に近い形にしている。

- **データセットの単位**: 各 `PTxxx_名前` (OpenNeuro は `PT030_OpenNeuro/dsXXXXXX`) を BIDS の1データセットとみなす。
  `$DEST` 自体と `PT030_OpenNeuro` は、複数のデータセットをまとめたディレクトリ。
- **セッションより下は元から BIDS の形**: zip の中はすべて `ses-XX/<datatype>/sub-XX_ses-XX[_run-N]_<suffix>.nii.gz` で、
  ファイル名の `sub-` / `ses-` は zip の場所と一致する (2026-12-10 に全 260,927 ファイルで確認)。名前は変えない。
- **足すファイル** (元のファイルは変えない):

  | ファイル | 内容 | 既にあるとき |
  |---|---|---|
  | `dataset_description.json` | `Name` (`FOMO260K <dataset>`)、`BIDSVersion`、`DatasetType: raw`、`License` (元の `LICENSE.txt` の `License:` 行。OpenNeuro は `PT030_OpenNeuro/LICENSE.txt`)、`SourceDatasets` (Hugging Face の FOMO260K) | 上書きしない |
  | `sub-XX/sub-XX_sessions.tsv` | 元の `participants.tsv` (1行 = 1セッション) から、その被験者の取り出し済みのセッションの行 (`session_id`, `age`, `sex`, ...)。空の値は `n/a` | 実行のたびに作り直す (取り出したセッションが増えれば行も増える) |
  | `.bidsignore` | BIDS に無い元のファイル (`mri_info.tsv`, `mapping.tsv`, `LICENSE.txt`, `undefined/`) を BIDS Validator の対象外にする | 上書きしない |

- **BIDS と違うまま残すもの** (元のデータとの対応を保つため、名前や中身を変えない):
  - 元の `participants.tsv` は1行 = 1セッション (`participant_id` と `session_id` の列がある)。BIDS では1行 = 1人。
    セッションごとの値は上の `sub-XX_sessions.tsv` にもある。
  - BIDS に無い接尾辞: `T1c` (造影 T1。BIDS なら `ce-<剤>_T1w`)、`gre`、`scan`、dwi の `dwi_bval0` / `dwi_bval1000` など
    (b 値ごとに分かれた画像で、`.bval` / `.bvec` は無い)。
  - BIDS に無い datatype: `undefined/` (全体で 42ファイル)。
  - 画像の JSON サイドカー (撮像パラメータ) は元から無い。撮像パラメータは元の `mri_info.tsv` にある (ただし zip の中身と食い違う行がある。下記)。
- **一部だけ取り出したとき** (T1w だけなど): 各データセットには取り出したファイルだけがある。`sub-XX_sessions.tsv` も取り出したセッションだけを載せる。

## 注意

- **どのファイルを取り出すかは、`mri_info.tsv` ではなく zip の中身から決める。**
  `mri_info.tsv` には、zip の中では `undefined/<sub>_<ses>_scan.nii.gz` になっているファイルを
  `anat/<sub>_<ses>_T1w.nii.gz` として載せている行がある (2026-12 の確認で、無作為に選んだ zip のファイルの約 15%。特に PT014_CoRR)。
  コピーした `mri_info.tsv` も元のままなので、ファイルの有無は `_extract/sessions.tsv` か実際のファイルで確認する。
- 2026-12-10 時点の数 (zip の中身から数えた。`DRY_RUN=1` で確認できる):

  | スクリプト | セッション | 被験者 | ファイル | 量 |
  |---|---:|---:|---:|---:|
  | `extract_fomo260k_t1w.sh` | 69,519 | 53,340 | 82,150 | 約 900GB |
  | `extract_fomo260k_t1w_t2w_flair.sh` | 69,519 | 53,340 | 126,999 | 約 1.2TB |
  | `extract_fomo260k_all.sh` | 77,589 | 55,378 | 260,927 | 約 1.7TB |
  | `PER_DATASET=2 FIRST_SESSION_ONLY=1` (T1w) | 58 | 58 | 84 | 約 1.0GB |

  - T1w が複数 (run-1, run-2, ...) あるセッション: 7,290。
  - T1w のあるセッションのうち、T2w もあるもの 21,915、FLAIR もあるもの 18,616。
  - PT007_ATAG と PT011_CFMM_7T は、T1 系の画像が `anat/*_MP2RAGE.nii.gz` で `anat/*_T1w` が無いので、T1w のスクリプトでは対象にならない。
- 同じ出力先で2つ同時には実行できない (`_extract/.lock` で止まる)。
- 元のデータには、ダウンロード途中のものと思われる zip 以外のファイル (`PT030_OpenNeuro/ds005460/sub-125/zikrLlBP`) がある。
  被験者のディレクトリにある zip 以外のファイルはコピーしないので、取り出し先には入らない。
- `/shared_datasets/BrainMRIDatasets/` には、別の人が作った `FOMO260K-T1w` (通し番号のファイル名) と
  `FOMO260K-FreeSurfer` がある。ここのスクリプトはそれらとは別の場所に書く。
