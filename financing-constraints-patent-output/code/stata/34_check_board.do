clear all
set more off
set linesize 200
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_final.dta", clear
global X  "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"
global XB "lnSize Lev ROA Growth Cashflow ATO Board Indep Dual Top1 TobinQ lnAge INST Mshare"
di "@@@ 原设定（lnBoard 二次取对数）@@@"
quietly reghdfe lpat SA $X, absorb(firmid year) vce(cluster firmid)
di "lpat b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
quietly reghdfe lgrant SA $X, absorb(firmid year) vce(cluster firmid)
di "lgrant b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
di "@@@ 修正设定（Board 已是对数，直接用）@@@"
quietly reghdfe lpat SA $XB, absorb(firmid year) vce(cluster firmid)
di "lpat b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
quietly reghdfe lgrant SA $XB, absorb(firmid year) vce(cluster firmid)
di "lgrant b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
di "@@@ 修正后 SA_res @@"
global XNB "Lev ROA Growth Cashflow ATO Board Indep Dual Top1 TobinQ INST Mshare"
quietly regress SA lnSize lnSize2 lnAge
predict SA_res2, resid
quietly reghdfe lpat SA_res2 $XNB, absorb(firmid year) vce(cluster firmid)
di "res lpat b=" %9.4f _b[SA_res2] " t=" %6.2f _b[SA_res2]/_se[SA_res2] " N=" e(N)
quietly reghdfe lgrant SA_res2 $XNB, absorb(firmid year) vce(cluster firmid)
di "res grant b=" %9.4f _b[SA_res2] " t=" %6.2f _b[SA_res2]/_se[SA_res2] " N=" e(N)
