#!/bin/bash
# FOMO260K: すべてのセッションについて、zip の中身 (全モダリティ) をすべて元のディレクトリ構成のまま取り出す。
# Slurm は使わず、zip のあるマシン (クラスタのマスター) で普通に実行する。zip 単位で JOBS 並列に処理する。
# 途中で止めても、もう一度実行すれば続きから処理する (取り出し済みのファイルは飛ばす)。
#
# 出力は元の FOMO260K と同じ構成 (zip の中のパスとファイル名も変えない):
#   $DEST/<dataset>/<sub>/<ses>/anat/<元のファイル名>
#     例: $DEST/PT002_Nigerian_Clinical/sub-71/ses-02/anat/sub-71_ses-02_run-1_T1w.nii.gz
#         $DEST/PT030_OpenNeuro/ds005581/sub-01/ses-01/anat/sub-01_ses-01_T1w.nii.gz
#   $DEST/participants.tsv など (元のルートと各 dataset の zip 以外のファイルをコピー)
#   $DEST/<dataset>/dataset_description.json, .bidsignore, sub-XX/sub-XX_sessions.tsv  (BIDS に近づけるために足すファイル)
#   $DEST/_extract/  sessions.tsv (取り出したセッションの一覧)、zip_index.tsv、logs/
#
# 全部で約 1.7TB。マスターの /dataset02 (空き約 1.6TB) には入らないので、既定の出力先は /shared_datasets。
# 開始前に空き容量を確認し、足りなければ止まる。
# 構成は T1w 用のスクリプトと同じなので、DEST を同じにすれば、取り出し済みの T1w などは飛ばして残りだけを足す。
#
# 使い方 (パラメータは環境変数で上書きする。追加の引数は fomo260k_extract.py にそのまま渡す):
#   DRY_RUN=1 bash scripts/fomo260k/extract/extract_fomo260k_all.sh                            # 対象と量を確認するだけ
#   PER_DATASET=2 FIRST_SESSION_ONLY=1 bash scripts/fomo260k/extract/extract_fomo260k_all.sh   # 動作確認用: PTxxx ごとに 2人ずつ
#   DATASETS='^PT021_IXI$' bash scripts/fomo260k/extract/extract_fomo260k_all.sh               # 一部の dataset だけ
#   bash scripts/fomo260k/extract/extract_fomo260k_all.sh                                      # 全員
# 詳しくは scripts/fomo260k/extract/README.md
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

SRC="${SRC:-/dataset02/mri_data/FOMO260K}"            # zip のある場所
DEST="${DEST:-/shared_datasets/BrainMRIDatasets/FOMO260K_unzipped}"
JOBS="${JOBS:-8}"                                     # 並列数 (ディスクの速さで決まるので多くしすぎない)
DATASETS="${DATASETS:-}"                              # dataset を絞る正規表現 (空 = 全部)
PER_DATASET="${PER_DATASET:-0}"                       # dataset (PTxxx) ごとに N人を無作為に選ぶ (0 = 全員)
GROUP_BY="${GROUP_BY:-top}"                           # PER_DATASET の単位: top (PTxxx ごと) / dataset (OpenNeuro の ds ごと)
SEED="${SEED:-0}"                                     # PER_DATASET の乱数シード
FIRST_SESSION_ONLY="${FIRST_SESSION_ONLY:-0}"         # 1 = 被験者ごとに最初のセッションだけ
DRY_RUN="${DRY_RUN:-0}"                               # 1 = 対象と量を表示するだけ

command -v python3 >/dev/null || { echo "ERROR: python3 がない" >&2; exit 1; }
args=(--src "$SRC" --dest "$DEST" --jobs "$JOBS" --per-dataset "$PER_DATASET"
      --group-by "$GROUP_BY" --seed "$SEED")
[ -n "$DATASETS" ] && args+=(--datasets "$DATASETS")
[ "$FIRST_SESSION_ONLY" = "1" ] && args+=(--first-session-only)
[ "$DRY_RUN" = "1" ] && args+=(--dry-run)

exec python3 -I "$SCRIPT_DIR/fomo260k_extract.py" all "${args[@]}" "$@"
