# -*- coding: utf-8 -*-
import pandas as pd, numpy as np, os
p = r'D:\金融大数据\上市公司 控制变量_剔除金融剔除ST或PT已缩尾_含DID.dta'
df = pd.read_stata(p, convert_categoricals=False)
print('shape', df.shape)
print('years', df.year.min(), df.year.max())
print(df.year.value_counts().sort_index().to_string())
print('\n--- DID ---')
print(df.DID.value_counts(dropna=False).to_string() if 'DID' in df else 'no DID')
print('\n--- cohort ---')
print(df.cohort.value_counts(dropna=False).sort_index().to_string() if 'cohort' in df else 'no cohort')
print('\n--- Treat/Post ---')
print(pd.crosstab(df.Treat, df.Post, dropna=False).to_string())
print('\n--- firms ---')
print('unique stkcd', df.stkcd.nunique())
print('\n--- missing of key vars ---')
for v in ['Size','Lev','ROA','Growth','Cashflow','ATO','Board','Indep','Dual','Top1','SOE','ListAge','TobinQ','INST','Mshare','Mfee','Big4','Loss','INV','FIXED','Age','FirmAge']:
    if v in df:
        print(v, 'miss%', round(df[v].isna().mean()*100,2))
print('\n--- dtypes sample ---')
print(df[['stkcd','year','省份','所属城市','citykey','DID','Treat','Post','SOE']].head(8).to_string())
print('\n--- 省份 count ---')
print(df['省份'].nunique(), df['省份'].dropna().unique()[:40])
print('\n--- Industry ---')
print(df['Industry'].nunique() if 'Industry' in df else 'none')
print(df['Industry'].dropna().unique()[:30])
