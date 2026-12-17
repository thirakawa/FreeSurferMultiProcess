# FreeSurfer × GNU Parallel

OpenBHB や FOMO260K などの MRI を FreeSurfer の `recon-all` で一括処理するスクリプト群です。
スクリプトは `scripts/<データセット>/<実行環境>/` に置きます。

| データセット | 実行環境 | 内容 | 使い方 |
|---|---|---|---|
| OpenBHB | Docker | 1台のサーバー。Docker コンテナ内の GNU Parallel で並列実行 | [`scripts/openbhb/docker/README.md`](scripts/openbhb/docker/README.md) |
| OpenBHB | Slurm + Singularity | Slurm クラスタ。被験者をノード数で分け、各ノードで GNU Parallel | [`scripts/openbhb/singularity/README.md`](scripts/openbhb/singularity/README.md) |
| FOMO260K | マスターで bash | zip を元の構成のまま取り出す (FreeSurfer はまだ無い) | [`scripts/fomo260k/extract/README.md`](scripts/fomo260k/extract/README.md) |

Docker 版と Slurm + Singularity 版は互いに独立していて、スクリプトを共有しません。
FreeSurfer のバージョンは 6.0 / 7.4.1 / 8.2.0 の3つ。

## ディレクトリ構成

```
.
├── containers/                   # イメージ (データセットによらず共通)
│   ├── docker/                   # Docker 版: Dockerfile_fs_<ver> と build.sh
│   └── singularity/              # Singularity 版: freesurfer_<ver>_parallel.def と build.sh (.sif もここに作る)
├── fs_license/license.txt        # FreeSurfer ライセンス (git 管理しないこと。すべての版で使う)
├── reports/                      # 解析結果のレポート (失敗のまとめ、公開データとの比較)。reports/README.md を参照
└── scripts/
    ├── openbhb/
    │   ├── docker/               # Docker 版: process_openbhb_<split>_<ver>.sh, recon_worker.sh, check_status.sh
    │   ├── singularity/          # Slurm + Singularity 版: submit_openbhb_<split>_<ver>.sh, submit_recon.sh,
    │   │                         #   recon_array_job.sh, recon_worker.sh, check_status.sh
    │   └── compare_openbhb_fs.py # OpenBHB 公開の FreeSurfer ROI 特徴量と自分の結果を比較する (解析用。どちらの版にも依存しない)
    └── fomo260k/
        └── extract/              # zip の取り出し: extract_fomo260k_{t1w,t1w_t2w_flair,all}.sh, fomo260k_extract.py
                                  # (FreeSurfer の実行スクリプトは今後 scripts/fomo260k/<実行環境>/ に置く)
```

## 出力先 (`SUBJECTS_DIR`)

どちらの版も `<OUTPUT_ROOT>/<dataset>/<split>/freesurfer_<ver>/` に保存する。

| 版 | `OUTPUT_ROOT` の既定値 |
|---|---|
| Docker 版 | `/raid/hirakawa/fs_output` |
| Slurm + Singularity 版 | `/shared_datasets/BrainMRIDatasets/fs_output` |
