clear all
set more off
set linesize 220
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear

*=== 被解释变量 ===
gen lgrant = ln(1+patent_grant)
gen lnongrant = ln(1+(patent_apply-inv_apply)) if patent_apply>=inv_apply
replace lnongrant = 0 if missing(lnongrant)

*=== 行业资产可抵押性：先算企业样本期均值，再取行业中位数 ===
bysort stkcd: egen fa_m = mean(FIXED)
bysort indid: egen collat = median(fa_m)
label var collat "行业资产可抵押性(行业中位固定资产占比)"

*=== 融资约束标准化（便于读交互）===
egen zSA = std(SA)

global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

di "@@@ 样本概况 @@@"
sum patent_apply patent_grant if !missing(lpat)
count if patent_apply==0 & !missing(lpat)
di "零专利申请占比 = " %6.4f r(N)/_N
tab year if !missing(lpat)

di "@@@ A1 基准 双向FE @@@"
quietly reghdfe lpat SA $X, absorb(firmid year) vce(cluster firmid)
di "lpat  b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

di "@@@ A2 加行业x年份FE @@@"
quietly reghdfe lpat SA $X, absorb(firmid year indid#year) vce(cluster firmid)
di "lpat  b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

di "@@@ A3 授权端 @@@"
quietly reghdfe lgrant SA $X, absorb(firmid year) vce(cluster firmid)
di "lgrant b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

di "@@@ A4 发明 @@@"
quietly reghdfe linv SA $X, absorb(firmid year) vce(cluster firmid)
di "linv  b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

di "@@@ B 交互：SA x 行业可抵押性 @@@"
gen SA_collat = SA*collat
quietly reghdfe lpat SA SA_collat collat $X, absorb(firmid year) vce(cluster firmid)
di "SA       b=" %9.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA]))
di "SAxcoll  b=" %9.4f _b[SA_collat] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA_collat]/_se[SA_collat])) " N=" e(N)

quietly reghdfe lpat zSA zSA_collat collat $X, absorb(firmid year) vce(cluster firmid)
di "check zSA ok"

di "@@@ C 负二项面板FE（对应贾俊生IRR写法）@@@"
xtset firmid year
quietly xtnbreg patent_apply SA $X i.year, fe
di "nbreg IRR=" %8.3f exp(_b[SA]) " z=" %6.2f _b[SA]/_se[SA] " N=" e(N)
quietly xtpoisson patent_apply SA $X i.year, fe
di "pois  IRR=" %8.3f exp(_b[SA]) " z=" %6.2f _b[SA]/_se[SA] " N=" e(N)

di "@@@ D DID：2021动产和权利担保统一登记 x 固定资产占比 @@@"
gen post21 = (year>=2021)
egen fa_med = median(FIXED), by(year)
gen byte lowfa = (FIXED <= fa_med) if !missing(FIXED)
gen DID21 = lowfa*post21
tab DID21
quietly reghdfe lpat DID21 $X, absorb(firmid year) vce(cluster firmid)
di "DID21->lpat  b=" %9.4f _b[DID21] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DID21]/_se[DID21])) " N=" e(N)
quietly reghdfe lpat DID21 $X if year>=2015, absorb(firmid year) vce(cluster firmid)
di "2015+ DID21->lpat b=" %9.4f _b[DID21] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DID21]/_se[DID21])) " N=" e(N)

di "@@@ E 2019 LPR改革 x 利息负担 @@@"
gen post19 = (year>=2019)
gen DID19 = lowfa*post19
quietly reghdfe lpat DID19 $X if year>=2015, absorb(firmid year) vce(cluster firmid)
di "DID19->lpat b=" %9.4f _b[DID19] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DID19]/_se[DID19])) " N=" e(N)

di "@@@ F collat 分布 @@@"
sum collat, detail
