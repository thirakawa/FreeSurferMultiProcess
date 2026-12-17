#!/bin/bash
# FOMO260K: T1w のあるセッションについて、T1w / T2w / FLAIR を元のディレクトリ構成のまま取り出す。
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
# 取り出すもの: anat/*_{T1w,T2w,FLAIR}.nii.gz (それぞれ run があればすべて)。
# T2w / FLAIR が無いセッション (T1w だけ) も対象で、T1w だけを取り出す。T1w の無いセッションは対象外。
# extract_fomo260k_t1w.sh と出力先・構成が同じなので、T1w だけ取り出した後に実行すると T2w / FLAIR だけを足す。
#
# 使い方 (パラメータは環境変数で上書きする。追加の引数は fomo260k_extract.py にそのまま渡す):
#   DRY_RUN=1 bash scripts/fomo260k/extract/extract_fomo260k_t1w_t2w_flair.sh                            # 対象と量を確認するだけ
#   PER_DATASET=2 FIRST_SESSION_ONLY=1 bash scripts/fomo260k/extract/extract_fomo260k_t1w_t2w_flair.sh   # 動作確認用: PTxxx ごとに 2人ずつ
#   DATASETS='^PT021_IXI$' bash scripts/fomo260k/extract/extract_fomo260k_t1w_t2w_flair.sh               # 一部の dataset だけ
#   bash scripts/fomo260k/extract/extract_fomo260k_t1w_t2w_flair.sh                                      # 全員
# 詳しくは scripts/fomo260k/extract/README.md
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

SRC="${SRC:-/dataset02/mri_data/FOMO260K}"            # zip のある場所
DEST="${DEST:-/shared_datasets/BrainMRIDatasets/fs_input/FOMO260K/rawdata}"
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

exec python3 -I "$SCRIPT_DIR/fomo260k_extract.py" t1w_t2w_flair "${args[@]}" "$@"
