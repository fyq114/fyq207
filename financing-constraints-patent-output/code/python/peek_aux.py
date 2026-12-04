# -*- coding: utf-8 -*-
import pandas as pd, numpy as np
base = r'D:\金融大数据'
paths = {
 'FC': base + r'\【2025最新】上市公司融资约束2000-2025\上市公司融资约束2000-2025（已剔除STPT已剔除金融业已缩尾）.dta',
 'PAT': base + r'\【2025最新】企业专利申请与获得数量\企业专利申请与获得数量（已剔除STPT已剔除金融业已缩尾）.dta',
}
for k, p in paths.items():
    try:
        d = pd.read_stata(p, convert_categoricals=False)
        print('='*20, k, d.shape)
        print(list(d.columns))
        print(d.head(3).to_string())
        ycol = [c for c in d.columns if 'year' in c.lower() or c in ('年份','Year')]
        print('year col', ycol)
        if ycol:
            print(d[ycol[0]].min(), d[ycol[0]].max())
    except Exception as e:
        print(k, 'ERR', e)
