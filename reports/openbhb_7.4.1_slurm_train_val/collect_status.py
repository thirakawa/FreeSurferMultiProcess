# reports/openbhb_7.4.1_slurm_train_val/subject_status.tsv を作るスクリプト (2026-12-02)。
# 使い方: python3 collect_status.py > subject_status.tsv  (Slurm マスターで実行。/shared_datasets と /dataset02 が見えること)
# 判定は scripts/openbhb/singularity/check_status.sh と同じ (recon-all.done に END_TIME があり、それより新しい recon-all.error がない = done)。
import os, re, csv, sys, glob
base='/shared_datasets/BrainMRIDatasets/fs_output/openBHB'
site={}
for r in csv.DictReader(open('/dataset02/mri_data/openBHB/participants.tsv'), delimiter='\t'):
    site['sub-'+r['participant_id'].split('.')[0]]=(r['site'].replace('.0',''), r['study'])
rows=[]
def rd(p):
    try: return open(p, errors='replace').read()
    except: return ''
for sp in ('train','val'):
    R=f'{base}/{sp}/freesurfer_7.4.1'
    for sd in sorted(glob.glob(f'{R}/sub-*')):
        s=os.path.basename(sd); sc=sd+'/scripts'
        done=rd(sc+'/recon-all.done'); err=os.path.exists(sc+'/recon-all.error')
        ok = 'END_TIME' in done and (not err or os.path.getmtime(sc+'/recon-all.done')>os.path.getmtime(sc+'/recon-all.error'))
        if ok: st='done'
        elif err: st='failed'
        elif os.path.exists(sc+'/recon-all.timeout'): st='timeout'
        else: st='interrupted'
        log=rd(sc+'/recon-all.log'); stat=rd(sc+'/recon-all-status.log')
        steps=[l[4:] for l in stat.splitlines() if l.startswith('#@#')]
        last=re.sub(r' (Mon|Tue|Wed|Thu|Fri|Sat|Sun) .*','',steps[-1]) if steps else ''
        notal='yes' if re.search(r'^CMDARGS.*-notal-check', done, re.M) else 'no'
        # previous attempts used -notal-check? (for failed after rerun)
        tried_notal = notal=='yes' or '-notal-check' in rd(sc+'/recon-all.cmd') or bool(re.search(r'recon-all -s \S+ .*-notal-check', log))
        cause=''
        if st=='failed':
            if 'Talairach failed' in log: cause='talairach_afd'
            elif 'mpr2mni305 failed' in log: cause='talairach (mpr2mni305)'
            elif 'mri_watershed Error' in log: cause='skull strip (mri_watershed)'
            elif 'could not find any valid peaks' in log or 'MRInormFindControlPoints failed' in log: cause='intensity normalization'
            elif last.startswith('Fix Topology'): cause='fix topology'
            else: cause='other: '+last
        elif st in ('timeout','interrupted'): cause=st+': '+last
        rt=re.search(r'^RUNTIME_HOURS\s+(\S+)', done, re.M)
        host=re.search(r'^HOST\s+(\S+)', done, re.M)
        si=site.get(s,('',''))
        rows.append([s,sp,si[0],si[1],st,notal,'yes' if tried_notal else 'no',cause,last, rt.group(1) if (ok and rt) else '', host.group(1) if (ok and host) else ''])
w=csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
w.writerow(['subject','split','site','study','status','notal_check','tried_notal_check','cause','last_step','runtime_hours','host'])
w.writerows(rows)
