clear all
set more off
set linesize 220
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear

gen lgrant = ln(1+patent_grant)
gen lnongrant = ln(1+(patent_apply-inv_apply)) if patent_apply>=inv_apply
replace lnongrant = 0 if missing(lnongrant)
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

*--- 行业内相对融资约束 ---
bysort indid year: egen SA_indmed = median(SA)
gen SA_rel = SA - SA_indmed
bysort year: egen SA_med = median(SA)
gen SA_dm = SA - SA_med

di "@@@ 1 行业内相对SA @@@"
quietly reghdfe lpat SA_rel $X, absorb(firmid year) vce(cluster firmid)
di "rel  b=" %9.4f _b[SA_rel] " t=" %6.2f _b[SA_rel]/_se[SA_rel] " N=" e(N)
quietly reghdfe lpat SA_dm $X, absorb(firmid year) vce(cluster firmid)
di "dm   b=" %9.4f _b[SA_dm] " t=" %6.2f _b[SA_dm]/_se[SA_dm] " N=" e(N)
quietly reghdfe lpat SA_rel $X, absorb(firmid year indid#year) vce(cluster firmid)
di "rel+iy b=" %9.4f _b[SA_rel] " t=" %6.2f _b[SA_rel]/_se[SA_rel] " N=" e(N)
quietly reghdfe lgrant SA_rel $X, absorb(firmid year indid#year) vce(cluster firmid)
di "rel+iy grant b=" %9.4f _b[SA_rel] " t=" %6.2f _b[SA_rel]/_se[SA_rel] " N=" e(N)

*--- 广延边际 / 集约边际（钱雪松逻辑）---
di "@@@ 2 广延/集约 @@@"
bysort stkcd (year): gen firstyr = year[1]
gen byte pre_pat = 0
replace pre_pat = 1 if patent_apply>0 & year<=2012
bysort stkcd: egen had_pre = max(pre_pat)
tab had_pre if !missing(lpat)

di "-- 有研发基础组 --"
quietly reghdfe lpat SA $X if had_pre==1, absorb(firmid year) vce(cluster firmid)
di "had=1 b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
di "-- 无研发基础组 --"
quietly reghdfe lpat SA $X if had_pre==0, absorb(firmid year) vce(cluster firmid)
di "had=0 b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
di "-- 集约边际：仅申请量>0 --"
quietly reghdfe lpat SA $X if patent_apply>0, absorb(firmid year) vce(cluster firmid)
di "inten b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)

*--- 稳健性：替换度量 ---
di "@@@ 3 替换融资约束度量 @@@"
foreach v in KZ WW FC {
  quietly reghdfe lpat `v' $X, absorb(firmid year) vce(cluster firmid)
  di "`v'  b=" %9.4f _b[`v'] " t=" %6.2f _b[`v']/_se[`v'] " N=" e(N)
}
di "@@@ 4 滞后一期 @@@"
xtset firmid year
gen LSA = L.SA
quietly reghdfe lpat LSA $X, absorb(firmid year) vce(cluster firmid)
di "LSA  b=" %9.4f _b[LSA] " t=" %6.2f _b[LSA]/_se[LSA] " N=" e(N)

di "@@@ 5 剔除疫情年份 @@@"
quietly reghdfe lpat SA $X if !inrange(year,2020,2022), absorb(firmid year) vce(cluster firmid)
di "nocovid b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)

di "@@@ 6 计数模型：行业+年份FE (无企业FE) @@@"
quietly ppmlhdfe patent_apply SA $X, absorb(indid year) vce(cluster firmid)
di "ppml IRR=" %8.3f exp(_b[SA]) " z=" %6.2f _b[SA]/_se[SA] " N=" e(N)

di "@@@ 7 分组异质性 @@@"
foreach g in 0 1 {
  quietly reghdfe lpat SA $X if SOE==`g', absorb(firmid year) vce(cluster firmid)
  di "SOE=`g' b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
}
bysort stkcd: egen fa_m = mean(FIXED)
bysort indid: egen collat = median(fa_m)
gen byte hicoll = (collat>=0.2) if !missing(collat)
foreach g in 0 1 {
  quietly reghdfe lpat SA $X if hicoll==`g', absorb(firmid year) vce(cluster firmid)
  di "hicoll=`g' b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
}
