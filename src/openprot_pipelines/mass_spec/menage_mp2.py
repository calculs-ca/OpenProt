from os.path import join as opj
import shutil
import argparse
import json

parser = argparse.ArgumentParser()
parser.add_argument('task_dir') 

root = '/project/def-xroucou/maxl/ms-3/.drypipe/'

def edit_task(edits, in_path, out_path):
    # edits = {'original': 'change'}
    with open(in_path, 'r') as f_read, open(out_path, 'w') as f_write:
        for l in f_read:
            for src, dst in edits.items():
                l = l.replace(src, dst)
            f_write.write(l)


def process_failed1(failed_list_file):
    comet_edits = {"-comet 1": "-comet 0", "-omssa 1":"-omssa 0", "phosphorylation":"Phosphorylation"}
    report_edits = {'-reports "0,1,2,3,4,5,6,7,8,9,10,11,12,13"': '-reports "13"'}
    with open(opj(root, 'failed1.txt'), 'r') as task_list:
        for task in task_list:
            task = task.strip().split('/')[1]
            task_step_path = opj(root, task, 'step-1.sh')
            backup_step_path = opj(root, task, 'copy-step-1.sh')
            shutil.copy(task_step_path, backup_step_path)
            edit_task(comet_edits, backup_step_path, task_step_path)
            task_step_path = opj(root, task, 'step-3.sh')
            backup_step_path = opj(root, task, 'copy-step-3.sh')
            shutil.copy(task_step_path, backup_step_path)
            edit_task(report_edits, backup_step_path, task_step_path)


def read_task_list(file_path):
    tasks = []
    with open(file_path, 'r') as f:
        for l in f:
            tasks.append(l.strip().split('/')[1])
    return tasks


def get_rsync_mgf_cmd(task_name):
    study, exp_name = task_name.split('-', 2)[1:]
    exp_name = exp_name.split('.')[0]
    src = f'/home/xroucou_group/no_backup/public_data/{study}/mgf/{exp_name}.mgf'
    dst = f'/scratch/maxl/mgf3-4/{study}/mgf/'
    return f'rsync -az --rsync-path="mkdir -p {dst} && rsync" {src} maxl@beluga.computecanada.ca:{dst}'


def get_rsync_task_cmd(batch_name, task_name):
    study, exp_name = task_name.split('-', 2)[1:]
    exp_name = exp_name.split('.')[0]
    src = f'/home/maxl/projects/def-xroucou/maxl/{batch_name}/output/{task_name}'
    dst = f'/scratch/maxl/{batch_name}/output/'
    rsync_output = f'rsync -az --rsync-path="mkdir -p {dst} && rsync" {src} maxl@beluga.computecanada.ca:{dst}'
    rsync_drypipe = f'rsync -az --rsync-path="mkdir -p {dst.replace("/output/", "/.drypipe/")} && rsync" {src.replace("/output/", "/.drypipe/")} maxl@beluga.computecanada.ca:{dst.replace("/output/", "/.drypipe/")}'
    return f'{rsync_output} && {rsync_drypipe}'


def gen_rsync_file_list(root, task_names):
    with open('rsync_file_list.txt', 'w') as f:
        for task_name in task_names:
            study, exp_name = task_name.split('-', 2)[1:]
            exp_name = exp_name.split('.')[0]
            f.write(f'/.drypipe/{task_name}/state.failed.4\n')
            f.write(f'/.drypipe/{task_name}/step-4.sh\n')
            f.write(f'/.drypipe/{task_name}/task-conf.json\n')
            f.write(f'/.drypipe/{task_name}/sbatch-launcher.sh\n')
            f.write(f'/.drypipe/{task_name}/task\n')
            f.write(f'/output/{task_name}/{exp_name}_Extended_PSM_Annotation_Report.txt\n')
            f.write(f'/output/{task_name}/m2r_config.json\n')


def edit_task_conf(task_dir):
    task_conf_file_path = opj(task_dir, 'task-conf.json')
    shutil.copy(task_conf_file_path, task_conf_file_path.replace('.json', '_backup.json'))
    conf = json.load(open(task_conf_file_path, 'r'))
    input_idx = {item['name']:idx for idx,item in enumerate(conf['inputs'])}
    study_name = conf['inputs'][input_idx['spectra_file']]['value'].split('/')[-3]
    exp_name = conf['inputs'][input_idx['spectra_file']]['value'].split('/')[-1].replace('.mgf', '')
    #conf['container'] = '/home/maxl/containers-libs-and-tools/mspipe-2.5.sif'
    conf['container'] = 'mspipe-2.5.sif'
    conf['python_bin'] = '/home/maxl/miniconda3/envs/openprot-prod/bin/python3'
    conf['extra_env']['__containers_dir'] = '/home/maxl/containers-libs-and-tools/'
    conf['extra_env']['APPTAINER_BIND'] = '/scratch/maxl/ms-4:/scratch/maxl/ms-4,/scratch/maxl/mgf3-4:/scratch/maxl/mgf3-4,/project/6006799:/project/6006799'
    conf['extra_env']['PYTHONPATH'] = '/home/maxl/altorf/python-lib:/home/maxl/altorf/DryPipe'
    conf['inputs'][input_idx['COMPOMICS_HOME']]['value'] = '/home/maxl/containers-libs-and-tools/compomics'
    conf['inputs'][input_idx['spectra_file']]['value'] = f'/scratch/maxl/mgf3-4/{study_name}/mgf/{exp_name}.mgf'
    with open(task_conf_file_path, 'w') as f:
        f.write(json.dumps(conf, indent=2))

def edit_m2r(task_dir):
    m2r_file_path = opj(task_dir.replace('.drypipe', 'output'), 'm2r_config.json')
    backup = m2r_file_path.replace('.json', '_backup.json')
    
    if not os.path.exists(backup):
        shutil.copy(m2r_file_path, backup)
        m2r = json.load(open(m2r_file_path, 'r'))
    else:
        m2r = json.load(open(backup, 'r'))
    
    # /nfs3_ib/ip32-ib/home/xroucou_group/no_backup/public_data/PXD011929/mgf/Homo_
    study_name = task_dir.split('/')[-1].split('-')[1]
    #study_name = m2r["general"]["mgf_path"].split('/')[7]
    exp_name = m2r["general"]["mgf_path"].split('/')[-1].replace('.mgf', '')
    m2r["general"]["mgf_path"] = f'/scratch/maxl/mgf3-4/{study_name}/mgf/{exp_name}.mgf'
    # /net/nfs-ip34/fast/roucou_temp /scratch/maxl/
    m2r["general"]["output_filename"] = m2r["general"]["output_filename"].replace('/net/nfs-ip34/fast/roucou_temp/', '/scratch/maxl/')
    m2r["percolator"]["-picked-protein"] = m2r["percolator"]["-picked-protein"].replace('/net/nfs-ip34/fast/roucou_temp/', '/scratch/maxl/')
    m2r["percolator"]["-results-proteins"] = m2r["percolator"]["-results-proteins"].replace('/net/nfs-ip34/fast/roucou_temp/', '/scratch/maxl/')
    m2r["percolator"]["-decoy-results-proteins"] = m2r["percolator"]["-decoy-results-proteins"].replace('/net/nfs-ip34/fast/roucou_temp/', '/scratch/maxl/')
    with open(m2r_file_path, 'w') as f:
        f.write(json.dumps(m2r, indent=2))


if __name__=="__main__":
    args = parser.parse_args()
    #failed_tasks = set(read_task_list('failed1.txt'))
    #ready_for_m2r = set(read_task_list('failed4.txt'))
    #ready_to_send = list(ready_for_m2r.intersection(failed_tasks))
    batch_name = 'ms-4'
    #root = f'/home/maxl/projects/def-xroucou/maxl/ms-4'
    with open(args.task_dir) as f:
        for d in f:
            d = d.strip()
            edit_task_conf(d)
            edit_m2r(d)
    #gen_rsync_file_list(root, ready_to_send)
    #cmd = f"rsync --progress -az --partial --files-from=rsync_file_list.txt /home/maxl/projects/def-xroucou/maxl/ms-4 maxl@beluga.computecanada.ca:/scratch/maxl/ms-4"
    
    #with open('rsync_mgfs.sh', 'w') as f:
        #for task_name in ready_to_send:
            #f.write(get_rsync_mgf_cmd(task_name))
            #f.write('\n')

