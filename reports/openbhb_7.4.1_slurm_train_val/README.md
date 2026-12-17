# OpenBHB train / val: FreeSurfer 7.4.1 の解析結果 (Slurm + Singularity) と `-notal-check` による再解析

- 作成日: 2026-12-02
- 対象:
  - train (3227人): `/shared_datasets/BrainMRIDatasets/fs_output/openBHB/train/freesurfer_7.4.1` (Slurm + Singularity で処理)
  - val (757人): `/shared_datasets/BrainMRIDatasets/fs_output/openBHB/val/freesurfer_7.4.1` (別サーバーの Docker で処理。Talairach の失敗分だけ Slurm + Singularity で再解析)
- 判定: [`scripts/openbhb/singularity/check_status.sh`](../../scripts/openbhb/singularity/check_status.sh) と同じ基準
  (`recon-all.done` に `END_TIME` があり、それより新しい `recon-all.error` がない = 完了)
- 被験者ごとの表: [`subject_status.tsv`](subject_status.tsv) (3984人。作成スクリプト: [`collect_status.py`](collect_status.py))

| 列 | 内容 |
|---|---|
| `subject`, `split`, `site`, `study` | 被験者 ID、train / val、`participants.tsv` の site と study |
| `status` | `done` / `failed` / `timeout` (24h で打ち切り) / `interrupted` (中断したまま) |
| `notal_check` | `yes` なら `-notal-check` を付けて完了した (`recon-all.done` の `CMDARGS` に `-notal-check` がある) |
| `tried_notal_check` | `-notal-check` での再解析を試した (失敗した人も含む) |
| `cause` | 完了しなかった原因 (`recon-all.log` から分類) |
| `last_step` | 最後に始めた recon-all のステップ |
| `runtime_hours` | 完了した被験者の所要時間 (`RUNTIME_HOURS`) |

## 要約

- **train は 3227人中 3131人 (97.0%)、val は 757人中 749人 (98.9%) が完了した。**
- 完了しなかった 104人 (train 96、val 8) は、**1人を除いてすべて site 38**。
  site 38 は train に 216人、val に 21人いて、完了したのは train 121人 (56%)、val 13人 (62%) だけ。
  val の失敗のまとめ ([`openbhb_val_recon_failures/`](../openbhb_val_recon_failures/)) と同じく、
  site 38 の raw 画像は背景 (空気) が明るく、FreeSurfer の前処理 (Talairach、強度の正規化、頭蓋除去) が失敗しやすい。
  site 38 以外で完了しなかったのは `sub-650323162497` (train, site 46, Fix Topology で失敗) の 1人だけ。
- Talairach failure detection (`talairach_afd`) で失敗した人 (train 73、val 7) を `-notal-check` で再解析し、
  **train 32人、val 6人 (計 38人) が完了**した。この 38人はすべて site 38。
  残りは、チェックを飛ばしても Talairach 変換が実際にずれているため、次の Intensity Normalization などで失敗した。
- `-notal-check` で完了した 38人は、Talairach 変換の品質チェックを通っていない。
  eTIV (推定頭蓋内容積) など Talairach 変換を使う値は、この 38人について確認するか、区別して扱う。

## 1. 全体の結果

| | 人数 | 完了 | うち `-notal-check` で完了 | 失敗 | 時間切れ (24h) | 中断 |
|---|---:|---:|---:|---:|---:|---:|
| train | 3227 | **3131** (97.0%) | 32 | 83 | 13 | 0 |
| val | 757 | **749** (98.9%) | 6 | 7 | 0 | 1 |

val の中断 1人 (`sub-547107069770`) は、Docker での処理が Fix Topology で止まったまま残っている人
(3バージョンすべてで Fix Topology から先に進まない。[`openbhb_val_recon_failures/`](../openbhb_val_recon_failures/) を参照)。

### site 38 とそれ以外

| | site 38: 人数 | site 38: 完了 | site 38 以外: 人数 | site 38 以外: 完了 |
|---|---:|---:|---:|---:|
| train | 216 | 121 (うち `-notal-check` 32) | 3011 | 3010 |
| val | 21 | 13 (うち `-notal-check` 6) | 736 | 736 |

## 2. 完了しなかった被験者の原因

`-notal-check` で再解析した人は、再解析での結果 (最後の原因) で数えている。

### train (96人)

| 原因 | 人数 | うち `-notal-check` で再解析した人 |
|---|---:|---:|
| 頭蓋除去の失敗 (`mri_watershed Error`) | 27 | 6 |
| Talairach 変換の失敗 (`mpr2mni305 failed`) | 19 | 2 |
| 強度の正規化の失敗 (`could not find any valid peaks` など) | 18 | 18 |
| Fix Topology の失敗 (`final distance error` など) | 16 | 8 |
| Fix Topology で 24h 時間切れ | 13 | 6 |
| その他 (CC Seg 2、EM Registration 1) | 3 | 1 |

時間切れの 13人のうち 7人は、最初の処理と、`RETRY_TIMEOUT=1` でのやり直しの 2回とも Fix Topology で 24h を超えた。

### val (8人)

| 原因 | 人数 |
|---|---:|
| 頭蓋除去の失敗 (`mri_watershed Error`) | 4 |
| Talairach 変換の失敗 (`mpr2mni305 failed`) | 2 |
| 強度の正規化の失敗 (`-notal-check` で再解析した後) | 1 |
| Fix Topology で中断 (Docker での処理) | 1 |

## 3. `-notal-check` による再解析

### 対象と方法

- 対象: `recon-all.error` があり、`recon-all.log` に `Talairach failed` (talairach_afd の不合格) がある人。
  train 73人、val 7人。`mpr2mni305 failed` (変換そのものの失敗) は対象外。
- 方法: `submit_recon.sh` の `FAILED_PATTERN` で対象を選び、`RECON_FLAGS='-all -notal-check'` で投入した。
  既存の被験者ディレクトリから `recon-all -s <sub> -all -notal-check` で最初からやり直す
  (前回のログは各被験者の `scripts/prev_<日時>/` に退避)。
  ```bash
  FAILED_PATTERN='Talairach failed' RECON_FLAGS='-all -notal-check' NUM_NODES=2 CPUS_PER_NODE=48 \
    EXCLUDE_NODES=node01,node02,node03,node04 PARTITION=a6000_ada,a6000,a100,pro6000,rtx8000 \
    bash scripts/openbhb/singularity/submit_openbhb_train_7.4.1.sh       # val は submit_openbhb_val_7.4.1.sh (NUM_NODES=1 CPUS_PER_NODE=8)
  ```
- val は Docker (`freesurfer_7.4.1` イメージ) で処理した結果を、Singularity イメージで再解析した。
  FreeSurfer のビルド (`freesurfer-linux-centos8_x86_64-7.4.1-20230613-7eb8460`)、`SUBJECTS_DIR=/output`、
  入力の `/input`、`fsaverage` のリンク先が同じなので、そのまま続きから使えた。

### 結果

| | 対象 | 完了 | 失敗 | 時間切れ (24h) |
|---|---:|---:|---:|---:|
| train (job 37741) | 73 | **32** | 35 | 6 |
| val (job 37796) | 7 | **6** | 1 | 0 |

失敗・時間切れの内訳 (train): 強度の正規化 18、Fix Topology の失敗 8 / 時間切れ 6、頭蓋除去 6、`mpr2mni305` 2、CC Seg 1。
val の失敗 1人 (`sub-352362867687`) も強度の正規化で失敗した。

### `-notal-check` で完了した 38人

eTIV などを使う解析では、`transforms/talairach.xfm` を目で確認するか、区別して扱う。
`subject_status.tsv` の `notal_check` 列が `yes` の人。

- train (32人): sub-137613044284, sub-140330630373, sub-146639891883, sub-296950225202, sub-326198300394,
  sub-346184404122, sub-346320393320, sub-348573416015, sub-442069078771, sub-453576742612, sub-462044176559,
  sub-462590078135, sub-518733647647, sub-545766225869, sub-553719287153, sub-557315657627, sub-566226278120,
  sub-572336248338, sub-593517093579, sub-599933244197, sub-600444550688, sub-613987073343, sub-654814550678,
  sub-723029434653, sub-757057096066, sub-776489659954, sub-787199115410, sub-842259835992, sub-914484668303,
  sub-918944432928, sub-949217685462, sub-968674783031
- val (6人): sub-122383009817, sub-287272151464, sub-385846642581, sub-557061769391, sub-715300585465, sub-954854557667

## 4. train の処理の経過 (Slurm + Singularity)

| 日時 (JST) | job | 内容 |
|---|---|---|
| 11/24 15:07 〜 11/25 02:06 | 36161 | テスト (2人、node03、32 CPU)。1人 10.2〜11.0時間 |
| 11/25 06:35 〜 11/28 18:23 | 36603 | 本番。8タスク × 48並列 (計 384人を同時に処理)。全パーティションを指定 |
| 11/28 18:25 〜 11/29 18:48 | 37467 | node02 のタスクを止め、残り 332人を node01〜04 を除いて再投入 (7タスク × 48並列、`RETRY_TIMEOUT=1`) |
| 11/30 10:47 〜 12/01 11:47 | 37741 | Talairach failure detection で失敗した 73人を `-notal-check` で再解析 (2タスク) |
| 11/30 16:39 〜 11/30 22:10 | 37796 | val の同じ 7人を `-notal-check` で再解析 (1タスク、8 CPU) |

- 本番の投入から全員の処理が一通り終わるまで約 4.5日 (11/25 06:35 〜 11/29 18:48)。
- 所要時間 (完了した被験者、1スレッド): train は中央値 8.4時間、平均 8.8時間、95% 点 17.5時間。
  ノードによる差が大きい (48並列で node23 は平均 6.0時間、node11 / 12 / 22 / 24 / 05 は 8〜10時間)。
- **node02 は 48並列で 1人平均 19.4時間かかり**、24h の時間切れも出たため途中で止め、残りを他のノードで処理した。
  node01〜04 (a6000_ada, 64 論理コア) は同じ型で、テスト (node03) でも遅かった。
  大きな投入では `EXCLUDE_NODES=node01,node02,node03,node04` にする (CLAUDE.md にも記載)。
- 配列タスクの sacct 上の状態: job 36603 までは、被験者が1人でも失敗したタスクが `FAILED` (ExitCode = 失敗人数) と表示されていた。
  37467 以降は、担当の全員を処理し終えたタスクは `COMPLETED` になる (`recon_array_job.sh` を修正)。

## 5. ログの場所

| | パス |
|---|---|
| 投入ごとのログ (train) | `/shared_datasets/BrainMRIDatasets/fs_output/openBHB/train/freesurfer_7.4.1/_logs/run_<日時>/` (上の各 job) |
| 投入ごとのログ (val、再解析) | `/shared_datasets/BrainMRIDatasets/fs_output/openBHB/val/freesurfer_7.4.1/_logs/run_20261130_163922/` |
| 最終状態の一覧 (2026-12-01) | 各 `freesurfer_7.4.1/_logs/final_status_20261201.tsv` (このレポートの `subject_status.tsv` の簡易版) |

## 6. 今後の候補

- 完了しなかった 104人は、ほぼすべて site 38 の画像の問題。一括のオプション変更で救える見込みは小さい。
  手作業で直す (頭蓋除去のパラメータ、Talairach の手動修正、コントロールポイントなど) か、解析から除外する。
- site 38 で完了した 134人 (train 121、val 13) も、前処理が難しい画像なので、結果の品質 (表面、セグメンテーション) を確認したほうがよい。
