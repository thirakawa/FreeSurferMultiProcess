#!/usr/bin/env python3
"""FOMO260K の zip (<dataset>/<sub>/<ses>.zip) を、元のディレクトリ構成のまま取り出す。

出力は3つのモードとも同じ並び (zip の中のパスとファイル名も変えない):

  <dest>/<dataset>/<sub>/<ses>/<zip 内のパス>
    例: <dest>/PT002_Nigerian_Clinical/sub-71/ses-02/anat/sub-71_ses-02_run-1_T1w.nii.gz
        <dest>/PT030_OpenNeuro/ds005581/sub-01/ses-01/anat/sub-01_ses-01_T1w.nii.gz
  <dest>/participants.tsv など    元のルートと、対象 dataset のディレクトリにある zip 以外のファイル (コピー)
  <dest>/_extract/                このスクリプトが作るもの (元のデータには無い):
      sessions.tsv                取り出したセッションの一覧 (T1w / T2w / FLAIR のパス、participants.tsv の情報)
      zip_index.tsv               zip の中身の一覧 (次回は新しく増えた zip だけを読む)
      logs/extract_<mode>_<日時>.tsv

BIDS との関係:
  zip の中は元から BIDS の形 (<ses>/<datatype>/sub-XX_ses-XX[_run-N]_<suffix>.nii.gz) なので、そのまま残す。
  各 dataset (<dest>/PTxxx_名前、OpenNeuro は <dest>/PT030_OpenNeuro/dsXXXXXX) を BIDS の1データセットとみなし、
  元のファイルは変えずに、BIDS 用のファイルを足す (既にあれば上書きしない。sessions.tsv は毎回作り直す):
    dataset_description.json    Name / BIDSVersion / DatasetType / License (元の LICENSE.txt から)
    sub-XX/sub-XX_sessions.tsv  元の participants.tsv (1行 = 1セッション) から、取り出したセッションの行
    .bidsignore                 BIDS に無い元のファイル (mri_info.tsv, mapping.tsv, LICENSE.txt, undefined/) を検証の対象外にする
  BIDS に無い接尾辞 (T1c, gre, dwi_bval1000 など) や datatype (undefined) は、元の名前のまま残す。

モードの違いは、取り出すファイルの範囲だけ (入口は同じディレクトリの extract_fomo260k_*.sh):

  t1w             T1w のあるセッションの anat/*_T1w.nii.gz (run-1, run-2, ... もすべて)
  t1w_t2w_flair   T1w のあるセッションの anat/*_{T1w,T2w,FLAIR}.nii.gz (すべての run。T2w / FLAIR が無いセッションは T1w だけ)
  all             すべてのセッションの、zip の中身すべて

同じ出力先に別のモードを重ねて実行してよい (例: t1w の後に all を実行すると、足りないファイルだけを足す)。

どのファイルを取り出すかは、メタデータ (mri_info.tsv) ではなく zip の中身から決める
(mri_info.tsv には、zip の中では undefined/..._scan.nii.gz になっているファイルを anat/..._T1w として載せている行がある)。

処理は zip 単位で並列 (--jobs プロセス) に行う。ファイルは一時ファイルに書いてから rename するので、
途中で止めても再実行すれば続きから処理する (同じサイズのファイルがあれば取り出し済みとして飛ばす)。
"""
import argparse
import csv
import fcntl
import glob
import json
import os
import random
import re
import shutil
import signal
import sys
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed

MODALITIES = {"t1w": ["T1w"], "t1w_t2w_flair": ["T1w", "T2w", "FLAIR"], "all": None}
IMG_MODS = ["T1w", "T2w", "FLAIR"]
# anat/ の下の <...>_<modality>.nii(.gz)。T1c, T1map, UNIT1, MP2RAGE, T2starw などは含まない
IMG_RE = re.compile(r"(?:^|/)anat/[^/]+_(?P<mod>T1w|T2w|FLAIR)\.nii(?:\.gz)?$")
WORK = "_extract"  # このスクリプトが作るものを置く <dest> の下のディレクトリ
INDEX_HEADER = ["zip", "member", "size"]
SESSIONS_COLS = ["dataset", "participant_id", "session_id", "zip", "session_dir",
                 "n_T1w", "n_T2w", "n_FLAIR", "T1w", "T2w", "FLAIR"]


def log(msg):
    print(f"[{time.strftime('%F %T')}] {msg}", file=sys.stderr, flush=True)


def human(nbytes):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(nbytes) < 1024 or unit == "TB":
            return f"{nbytes:.1f}{unit}" if unit != "B" else f"{nbytes}B"
        nbytes /= 1024


def same_size(path, size):
    return os.path.exists(path) and os.path.getsize(path) == size


# ---------------------------------------------------------------- zip の一覧と中身の索引

def find_zips(src):
    """src 以下の <dataset>/<sub>/<ses>.zip を列挙する (隠しディレクトリ .cache などは見ない)。"""
    out = []
    for root, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in files:
            if f.endswith(".zip") and not f.startswith("."):
                out.append(os.path.relpath(os.path.join(root, f), src))
    return sorted(out)


def parse_zip_rel(rel):
    """'PT030_OpenNeuro/ds005581/sub-01/ses-01.zip' -> (dataset, sub, ses)。形が違えば None。"""
    parts = rel.split("/")
    if len(parts) < 3:
        return None
    ses, sub, dataset = parts[-1][:-4], parts[-2], "/".join(parts[:-2])
    if not (sub.startswith("sub-") and ses.startswith("ses-")):
        return None
    return dataset, sub, ses


def list_zip(args):
    src, rel = args
    try:
        with zipfile.ZipFile(os.path.join(src, rel)) as zf:
            return rel, [(i.filename, i.file_size) for i in zf.infolist() if not i.is_dir()], None
    except Exception as e:  # 壊れた zip など
        return rel, None, f"{type(e).__name__}: {e}"


def load_index(path):
    index = {}
    if not os.path.exists(path):
        return index
    with open(path, newline="") as f:
        r = csv.reader(f, delimiter="\t")
        next(r, None)
        for z, member, size in r:
            index.setdefault(z, [])
            if member:  # 中身が空の zip は member が空の行で記録している
                index[z].append((member, int(size)))
    return index


def update_index(src, work_dir, jobs, rebuild):
    """zip の中身の索引を作る / 更新する。新しい zip だけを並列に読む。"""
    path = os.path.join(work_dir, "zip_index.tsv")
    src_file = os.path.join(work_dir, "zip_index_src.txt")
    old_src = open(src_file).read().strip() if os.path.exists(src_file) else None
    if old_src is not None and old_src != src:
        log(f"索引の作成元 ({old_src}) が --src と違うので作り直す")
        rebuild = True
    index = {} if rebuild else load_index(path)

    log(f"zip を列挙: {src}")
    zips = find_zips(src)
    if not zips:
        sys.exit(f"ERROR: {src} に zip がない")
    on_disk = set(zips)
    removed = [z for z in index if z not in on_disk]
    for z in removed:
        del index[z]
    todo = [z for z in zips if z not in index]
    log(f"zip {len(zips)}個 (索引済み {len(zips) - len(todo)}、新規 {len(todo)}、消えたもの {len(removed)})")

    errors = []
    if todo:
        t0 = time.time()
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            for n, (rel, members, err) in enumerate(
                    ex.map(list_zip, [(src, z) for z in todo], chunksize=64), 1):
                if err:
                    errors.append((rel, err))
                else:
                    index[rel] = members
                if n % 10000 == 0 or n == len(todo):
                    log(f"  中身を読んだ zip {n}/{len(todo)} ({time.time() - t0:.0f}秒)")
    if todo or removed or not os.path.exists(path):
        tmp = path + ".tmp"
        with open(tmp, "w", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(INDEX_HEADER)
            for z in sorted(index):
                if index[z]:
                    w.writerows((z, m, s) for m, s in index[z])
                else:
                    w.writerow((z, "", 0))
        os.replace(tmp, path)
        with open(src_file, "w") as f:
            f.write(src + "\n")
    if errors:
        log(f"WARN: 読めなかった zip {len(errors)}個 (取り出しの対象外。例: {errors[0][0]}: {errors[0][1]})")
        with open(os.path.join(work_dir, "zip_index_errors.tsv"), "w") as f:
            f.writelines(f"{z}\t{e}\n" for z, e in errors)
    return index


# ---------------------------------------------------------------- 対象の選択

def ses_sort_key(ses):
    m = re.search(r"(\d+)", ses)
    return (int(m.group(1)) if m else float("inf"), ses)


def safe_relpath(member, ses):
    """zip 内のパスを、セッションのディレクトリ (<ses>/) からの相対パスにする。
    zip 内は普通 '<ses>/anat/...' の形。先頭が <ses>/ でなければそのまま <ses>/ の下に置く。
    絶対パスや .. を含むもの (zip の外に書くおそれ) は None。"""
    parts = member.split("/")
    if member.startswith("/") or ".." in parts or "" in parts:
        return None
    if parts[0] == ses:
        parts = parts[1:]
    return "/".join(parts) if parts else None


def select_sessions(index, args):
    mods = MODALITIES[args.mode]
    sessions = []
    for z, members in index.items():
        p = parse_zip_rel(z)
        if p is None:
            continue
        dataset, sub, ses = p
        if args.datasets and not re.search(args.datasets, dataset):
            continue
        imgs = defaultdict(list)  # modality -> [(member, size)]
        for m, size in members:
            mm = IMG_RE.search(m)
            if mm:
                imgs[mm.group("mod")].append((m, size))
        if mods is not None and not imgs["T1w"]:
            continue
        sessions.append(dict(zip=z, dataset=dataset, sub=sub, ses=ses, members=members, imgs=imgs))

    if args.first_session_only:
        first = {}
        for s in sessions:
            k = (s["dataset"], s["sub"])
            if k not in first or ses_sort_key(s["ses"]) < ses_sort_key(first[k]["ses"]):
                first[k] = s
        sessions = list(first.values())

    if args.per_dataset > 0:
        groups = defaultdict(set)
        for s in sessions:
            g = s["dataset"].split("/")[0] if args.group_by == "top" else s["dataset"]
            groups[g].add((s["dataset"], s["sub"]))
        chosen = set()
        for g in sorted(groups):
            subs = sorted(groups[g])
            rng = random.Random(f"{args.seed}:{g}")
            chosen.update(rng.sample(subs, min(args.per_dataset, len(subs))))
        sessions = [s for s in sessions if (s["dataset"], s["sub"]) in chosen]

    return sorted(sessions, key=lambda s: (s["dataset"], s["sub"], ses_sort_key(s["ses"])))


def session_dir(dest, s):
    return os.path.join(dest, s["dataset"], s["sub"], s["ses"])


def plan_outputs(dest, s, mode):
    """セッション s で取り出すファイル: [(member, size, out_path)]。不正なパスは ValueError。"""
    if mode == "all":
        members = s["members"]
    else:
        members = [ms for mod in MODALITIES[mode] for ms in s["imgs"][mod]]
    outs = []
    for m, size in sorted(members):
        rel = safe_relpath(m, s["ses"])
        if rel is None:
            raise ValueError(f"{s['zip']}: 不正なパス {m}")
        outs.append((m, size, os.path.join(session_dir(dest, s), rel)))
    return outs


# ---------------------------------------------------------------- 取り出し (1 zip = 1 タスク)

def copy_member(zf, member, out):
    """zip の member を out に書く。一時ファイルに書いてから rename する (zipfile が CRC を確認する)。"""
    for stale in glob.glob(glob.escape(out) + ".tmp*"):  # 前回中断したときの残り
        os.remove(stale)
    tmp = f"{out}.tmp{os.getpid()}"
    try:
        with zf.open(member) as r, open(tmp, "wb") as w:
            shutil.copyfileobj(r, w, 1 << 20)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def task_extract(src, z, outs):
    """outs: [(member, size, out_path)]。同じサイズのファイルがあるものは飛ばす。"""
    t0 = time.time()
    todo = [(m, s, o) for m, s, o in outs if not same_size(o, s)]
    if not todo:
        return z, "skip", 0, 0, 0.0, ""
    try:
        with zipfile.ZipFile(os.path.join(src, z)) as zf:
            for m, s, o in todo:
                os.makedirs(os.path.dirname(o), exist_ok=True)
                copy_member(zf, m, o)
        return z, "done", len(todo), sum(s for _, s, _ in todo), time.time() - t0, ""
    except Exception as e:
        return z, "error", 0, 0, time.time() - t0, f"{type(e).__name__}: {e}"


def _worker_init():
    # Ctrl-C は親プロセスだけが受ける。子は実行中の zip を最後まで処理して終わる (書きかけのファイルを残さない)
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def _raise_interrupt(*_):
    raise KeyboardInterrupt


def run_tasks(tasks, jobs, log_path, total_bytes):
    """tasks: [(zip, outs)] を並列に取り出し、結果を log_path (TSV) に書く。"""
    counts = defaultdict(int)
    failed = set()
    done_bytes = 0
    t0 = time.time()
    with open(log_path, "w", newline="") as lf, \
            ProcessPoolExecutor(max_workers=jobs, initializer=_worker_init) as ex:
        w = csv.writer(lf, delimiter="\t", lineterminator="\n")
        w.writerow(["zip", "status", "files", "bytes", "seconds", "message"])
        futs = [ex.submit(task_extract, *t) for t in tasks]
        try:
            for n, fut in enumerate(as_completed(futs), 1):
                z, status, nf, nb, sec, msg = fut.result()
                counts[status] += 1
                done_bytes += nb
                w.writerow([z, status, nf, nb, f"{sec:.1f}", msg])
                if status == "error":
                    failed.add(z)
                    log(f"ERROR: {z}: {msg}")
                if n % 1000 == 0 or n == len(futs):
                    lf.flush()
                    el = time.time() - t0
                    rate = done_bytes / el if el > 0 else 0
                    eta = (total_bytes - done_bytes) / rate if rate > 0 else 0
                    log(f"  {n}/{len(futs)} zip (done {counts['done']}, skip {counts['skip']}, "
                        f"error {counts['error']})  {human(done_bytes)} / {human(total_bytes)}  "
                        f"{human(rate)}/s  残り約 {eta / 60:.0f}分")
        except KeyboardInterrupt:
            log("中断。実行中の zip が終わるのを待って終了する (再実行すれば続きから処理する)")
            ex.shutdown(wait=False, cancel_futures=True)
            raise
    return counts, failed


# ---------------------------------------------------------------- メタデータと sessions.tsv

def copy_metadata(src, dest, datasets):
    """ルートと対象 dataset のディレクトリ (PT030_OpenNeuro は ds の階層も) にある zip 以外のファイル
    (participants.tsv, mri_info.tsv, mapping.tsv, LICENSE.txt, README.md など) をコピーする。隠しファイルは除く。"""
    dirs = {""}
    for d in datasets:
        parts = d.split("/")
        dirs.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
    n = 0
    for d in sorted(dirs):
        sdir = os.path.join(src, d)
        for f in sorted(os.listdir(sdir)):
            sp = os.path.join(sdir, f)
            if f.startswith(".") or f.endswith(".zip") or not os.path.isfile(sp):
                continue
            dp = os.path.join(dest, d, f)
            if same_size(dp, os.path.getsize(sp)):
                continue
            os.makedirs(os.path.dirname(dp), exist_ok=True)
            shutil.copy2(sp, dp)
            n += 1
    return n


BIDS_VERSION = "1.10.0"
SOURCE_URL = "https://huggingface.co/datasets/FOMO-MRI/FOMO260K"
BIDSIGNORE = """# fomo260k_extract.py が作成。元の FOMO260K にある BIDS 以外のファイル
mri_info.tsv
mapping.tsv
LICENSE.txt
**/undefined/
"""


def find_license(src, dataset):
    """dataset のディレクトリか、その親 (PT030_OpenNeuro など) の LICENSE.txt の 'License: ...' 行。"""
    parts = dataset.split("/")
    for i in range(len(parts), 0, -1):
        path = os.path.join(src, *parts[:i], "LICENSE.txt")
        if os.path.exists(path):
            with open(path, errors="replace") as f:
                for line in f:
                    if line.startswith("License:"):
                        return line[len("License:"):].strip().rstrip(".")
    return None


def write_if_absent(path, text):
    if os.path.exists(path):
        return False
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def write_bids_files(src, dest, sessions, failed):
    """各 dataset に dataset_description.json と .bidsignore を (無ければ) 作り、
    今回の対象の被験者について sub-XX/sub-XX_sessions.tsv を作り直す。作ったファイルの数を返す。"""
    n = 0
    subjects = defaultdict(set)  # dataset -> {sub}
    for s in sessions:
        if s["zip"] not in failed:
            subjects[s["dataset"]].add(s["sub"])
    for dataset, subs in sorted(subjects.items()):
        droot = os.path.join(dest, dataset)
        desc = {"Name": f"FOMO260K {dataset}", "BIDSVersion": BIDS_VERSION, "DatasetType": "raw"}
        lic = find_license(src, dataset)
        if lic:
            desc["License"] = lic
        desc["SourceDatasets"] = [{"URL": SOURCE_URL}]
        desc["GeneratedBy"] = [{"Name": "fomo260k_extract.py",
                                "Description": "FOMO260K の zip を元のディレクトリ構成のまま取り出し、BIDS 用のファイルを足した"}]
        n += write_if_absent(os.path.join(droot, "dataset_description.json"),
                             json.dumps(desc, ensure_ascii=False, indent=2) + "\n")
        n += write_if_absent(os.path.join(droot, ".bidsignore"), BIDSIGNORE)

        # 元の participants.tsv (participant_id, session_id, age, sex, ...) -> sub-XX/sub-XX_sessions.tsv
        ptsv = os.path.join(src, dataset, "participants.tsv")
        rows = defaultdict(dict)  # sub -> {ses: row}
        cols = []
        if os.path.exists(ptsv):
            with open(ptsv, newline="") as f:
                r = csv.DictReader(f, delimiter="\t")
                cols = [c for c in r.fieldnames if c not in ("participant_id", "session_id")]
                for row in r:
                    rows[row["participant_id"]][row["session_id"]] = row
        for sub in sorted(subs):
            sdir = os.path.join(droot, sub)
            sess = sorted((d for d in os.listdir(sdir) if d.startswith("ses-")
                           and os.path.isdir(os.path.join(sdir, d))), key=ses_sort_key)
            if not sess:
                continue
            path = os.path.join(sdir, f"{sub}_sessions.tsv")
            tmp = path + ".tmp"
            with open(tmp, "w", newline="") as f:
                w = csv.writer(f, delimiter="\t", lineterminator="\n")
                w.writerow(["session_id"] + cols)
                for ses in sess:
                    row = rows.get(sub, {}).get(ses, {})
                    w.writerow([ses] + [row.get(c) or "n/a" for c in cols])
            os.replace(tmp, path)
            n += 1
    return n


def read_participants(src):
    path = os.path.join(src, "participants.tsv")
    if not os.path.exists(path):
        return [], {}
    with open(path, newline="") as f:
        r = csv.DictReader(f, delimiter="\t")
        extra = [c for c in r.fieldnames if c not in ("dataset", "participant_id", "session_id")]
        return extra, {(row["dataset"], row["participant_id"], row["session_id"]): row for row in r}


def write_sessions(src, dest, work_dir, sessions, failed):
    """<dest>/_extract/sessions.tsv を更新する。前回までの行は残し、今回のセッションの行を上書き・追加する。
    T1w / T2w / FLAIR 列は、ディスクにあるファイルの <dest> からの相対パス (複数は ';' 区切り)。"""
    extra_cols, participants = read_participants(src)
    path = os.path.join(work_dir, "sessions.tsv")
    rows = {}
    if os.path.exists(path):
        with open(path, newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                rows[row["zip"]] = row
    for s in sessions:
        if s["zip"] in failed:
            continue
        row = dict(dataset=s["dataset"], participant_id=s["sub"], session_id=s["ses"], zip=s["zip"],
                   session_dir=os.path.relpath(session_dir(dest, s), dest))
        for mod in IMG_MODS:
            row[f"n_{mod}"] = len(s["imgs"][mod])
            paths = []
            for m, size in sorted(s["imgs"][mod]):
                rel = safe_relpath(m, s["ses"])
                out = os.path.join(session_dir(dest, s), rel) if rel else None
                if out and same_size(out, size):
                    paths.append(os.path.relpath(out, dest))
            row[mod] = ";".join(paths)
        p = participants.get((s["dataset"], s["sub"], s["ses"]), {})
        row.update({c: p.get(c, "") for c in extra_cols})
        rows[s["zip"]] = row
    cols = SESSIONS_COLS + extra_cols
    tmp = path + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for k in sorted(rows):
            w.writerow({c: rows[k].get(c, "") for c in cols})
    os.replace(tmp, path)
    return path, len(rows)


# ---------------------------------------------------------------- main

def check_space(dest, need, force):
    free = shutil.disk_usage(dest).free
    log(f"書き込む量 約 {human(need)}、{dest} の空き {human(free)}")
    if need * 1.05 > free:
        msg = f"空きが足りない (必要 約 {human(need)} + 5%、空き {human(free)})"
        if not force:
            sys.exit(f"ERROR: {msg}。--datasets / --per-dataset で絞るか、--force で続行する")
        log(f"WARN: {msg}。--force なので続行する")


def acquire_lock(work_dir):
    fd = open(os.path.join(work_dir, ".lock"), "w")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"ERROR: 同じ出力先で別の取り出しが実行中 ({work_dir}/.lock)")
    return fd


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=list(MODALITIES))
    ap.add_argument("--src", required=True, help="FOMO260K のルート (PTxxx_* と participants.tsv がある場所)")
    ap.add_argument("--dest", required=True, help="出力先")
    ap.add_argument("--jobs", type=int, default=8, help="並列数 (プロセス数)。既定 8")
    ap.add_argument("--datasets", default="", help="対象の dataset を絞る正規表現 (例: '^PT001_|^PT021_IXI$')")
    ap.add_argument("--per-dataset", type=int, default=0,
                    help="dataset ごとに N人 (被験者) を無作為に選ぶ (0 = 全員)")
    ap.add_argument("--group-by", choices=["top", "dataset"], default="top",
                    help="--per-dataset の単位。top = PTxxx ごと (PT030_OpenNeuro は全体で1つ)、dataset = ds ごと")
    ap.add_argument("--seed", default="0", help="--per-dataset の乱数シード")
    ap.add_argument("--first-session-only", action="store_true", help="被験者ごとに最初のセッションだけにする")
    ap.add_argument("--dry-run", action="store_true", help="対象と量を表示するだけで取り出さない (索引は作る)")
    ap.add_argument("--rebuild-index", action="store_true", help="zip の中身の索引を作り直す")
    ap.add_argument("--force", action="store_true", help="空き容量が足りなくても続行する")
    args = ap.parse_args()

    src = os.path.abspath(args.src)
    dest = os.path.abspath(args.dest)
    if not os.path.isdir(src):
        sys.exit(f"ERROR: {src} がない")
    if dest == src or dest.startswith(src + os.sep) or src.startswith(dest + os.sep):
        sys.exit("ERROR: --dest と --src は互いに含まない場所にする")
    work_dir = os.path.join(dest, WORK)
    os.makedirs(os.path.join(work_dir, "logs"), exist_ok=True)
    lock = acquire_lock(work_dir)  # noqa: F841 (プロセス終了まで保持)

    index = update_index(src, work_dir, args.jobs, args.rebuild_index)
    sessions = select_sessions(index, args)
    if not sessions:
        sys.exit("ERROR: 対象のセッションがない (--datasets などの条件を確認する)")

    tasks, total, need, n_files = [], 0, 0, 0
    n_mod = defaultdict(int)
    for s in sessions:
        try:
            outs = plan_outputs(dest, s, args.mode)
        except ValueError as e:
            log(f"WARN: {e} (このセッションは対象外)")
            continue
        for _, size, out in outs:
            total += size
            if not same_size(out, size):
                need += size
        n_files += len(outs)
        for mod in IMG_MODS:
            if s["imgs"][mod]:
                n_mod[mod] += 1
        tasks.append((src, s["zip"], outs))

    n_subj = len({(s["dataset"], s["sub"]) for s in sessions})
    what = {"t1w": "T1w (すべての run)", "t1w_t2w_flair": "T1w / T2w / FLAIR (すべての run)",
            "all": "zip の中身すべて"}[args.mode]
    log(f"取り出すもの: {what}")
    log(f"対象: セッション {len(sessions)} (被験者 {n_subj}人)、ファイル {n_files}個、"
        f"合計 {human(total)} (未取り出し {human(need)})")
    log("  T1w / T2w / FLAIR のあるセッション: " + "、".join(f"{m} {n_mod[m]}" for m in IMG_MODS)
        + f"。T1w が複数あるセッション {sum(1 for s in sessions if len(s['imgs']['T1w']) > 1)}")
    by_group = defaultdict(int)
    for s in sessions:
        by_group[s["dataset"].split("/")[0]] += 1
    log("dataset (PTxxx) ごとのセッション数: " + ", ".join(f"{g}={n}" for g, n in sorted(by_group.items())))

    if args.dry_run:
        for _, z, outs in tasks[:3]:
            log(f"  例: {z} -> " + ", ".join(os.path.relpath(o, dest) for _, _, o in outs[:4])
                + (" ..." if len(outs) > 4 else ""))
        log("--dry-run なので取り出さずに終わる")
        return 0

    check_space(dest, need, args.force)
    copied = copy_metadata(src, dest, {s["dataset"] for s in sessions})
    log(f"メタデータ (participants.tsv など zip 以外のファイル) を {copied}個コピーした")

    log_path = os.path.join(work_dir, "logs", f"extract_{args.mode}_{time.strftime('%Y%m%d_%H%M%S')}.tsv")
    log(f"取り出し開始: {len(tasks)} zip、{args.jobs} 並列。ログ: {log_path}")
    signal.signal(signal.SIGTERM, _raise_interrupt)
    counts, failed = run_tasks(tasks, args.jobs, log_path, need)

    nb = write_bids_files(src, dest, sessions, failed)
    log(f"BIDS 用のファイル (dataset_description.json, .bidsignore, sub-XX_sessions.tsv) を {nb}個書いた")
    path, n = write_sessions(src, dest, work_dir, sessions, failed)
    log(f"セッションの一覧を更新: {path} ({n} セッション)")
    log(f"終了: done {counts['done']}、skip (取り出し済み) {counts['skip']}、error {counts['error']}")
    if counts["error"]:
        log(f"失敗した zip は {log_path} の status=error の行。再実行すると失敗分だけやり直す")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
