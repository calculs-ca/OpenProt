import glob
import pandas as pd

samplesheets_path="/project/def-xroucou/openprot-v3/valeria-openprot/src/openprot_pipelines/mass_spec/samplesheets"
smsh_files=glob.glob(f'{samplesheets_path}/*')

mod_combs = []
for file in smsh_files:
    if 'work-chunks' in file: continue
    df=pd.read_csv(file, sep='\t')
    #print(file)
    #df.drop_duplicates(['fixmods_list','variable_mods_list'], inplace=True)
    #try:
    if df['fixmods_list'].isna().all():
        df['fixmods_list']=''
    df['fixmods_list'] = df['fixmods_list'].apply(lambda x: sorted(x.split(', ')))
    #except:
    #    print(f'sckip {file}, no fixed mods')
    #    continue
    df['variable_mods_list'] = df['variable_mods_list'].apply(lambda x: sorted(x.split(', ')))
    for i, row in df.iterrows():
        mods_aa='|'.join(row['fixmods_list']) + '||' + '|'.join(row['variable_mods_list'])
        f=list(set([m.split(' of')[0] for m in row['fixmods_list']]))
        v=list(set([m.split(' of')[0] for m in row['variable_mods_list']]))
        mods='|'.join(f) + '||' + '|'.join(v)
        mod_combs.append([ row['sample'], len(row['fixmods_list']), len(row['variable_mods_list']), mods_aa, len(f), len(v), mods])
mod_combs = pd.DataFrame(mod_combs, columns=['sample','n_fix_aa', 'n_var_aa', 'mods_aa','n_fix', 'n_var', 'mods'])
mod_combs['1+_2+_aa'] = ((mod_combs['n_fix_aa']>1) & (mod_combs['n_var_aa']>2))
mod_combs['1_3+_aa'] = ((mod_combs['n_fix_aa']==1) & (mod_combs['n_var_aa']>3))
mod_combs['1+_2+'] = ((mod_combs['n_fix']>1) & (mod_combs['n_var']>2))
#print(mod_combs)
print('per aa')
print(mod_combs['1+_2+_aa'].value_counts())
print(mod_combs[['n_fix_aa', 'n_var_aa']].value_counts())
print(mod_combs[mod_combs['1+_2+_aa']][['mods']].value_counts())
print(mod_combs['1_3+_aa'].value_counts())
print(len(mod_combs))

#print('per name')
#print(mod_combs['1+_2+'].value_counts())
#print(mod_combs[['n_fix', 'n_var']].value_counts())

 